export type CampusBrowserPresentation =
  | "embedded"
  | "detached"
  | "external"
  | "unavailable";

export type CampusBrowserCapability = {
  supported?: boolean;
  status?: string;
  presentation?: CampusBrowserPresentation;
  states?: Array<{
    profile?: string;
    placement?: string;
    surface_mode?: "window" | "embedded" | "hidden";
    presentation?: CampusBrowserPresentation;
    phase?: string;
  }>;
};

export const campusPresentationEvent = "sjtu-campus-presentation";
const windowProfiles = new Set<string>();
export const browserWindowRequested = (profile: string) =>
  windowProfiles.has(profile);
export function setBrowserWindowRequested(profile: string, detached: boolean) {
  if (windowProfiles.has(profile) === detached) return;
  if (detached) windowProfiles.add(profile);
  else windowProfiles.delete(profile);
  window.dispatchEvent(
    new CustomEvent(campusPresentationEvent, { detail: { profile, detached } }),
  );
}
export function resetBrowserPresentationForTest() {
  windowProfiles.clear();
}

export function browserProfilePresentation(
  value: CampusBrowserCapability | null | undefined,
  profile: string,
  fallback: CampusBrowserPresentation | null = null,
  useRequestedMode = true,
): CampusBrowserPresentation | null {
  if (value?.supported === false || value?.status === "unsupported")
    return "unavailable";
  if (useRequestedMode && browserWindowRequested(profile)) return "detached";
  const state = Array.isArray(value?.states)
    ? value.states.find((item) => item.profile === profile)
    : undefined;
  if (state?.surface_mode === "window" || state?.placement === "detached")
    return "detached";
  if (state?.surface_mode === "embedded" || state?.placement === "embedded")
    return "embedded";
  if (state?.presentation) return browserPresentation(state, fallback);
  return browserPresentation(value, fallback);
}

export function browserPresentation(
  value: (CampusBrowserCapability & { status?: string }) | null | undefined,
  fallback: CampusBrowserPresentation | null = null,
): CampusBrowserPresentation | null {
  if (!value) return fallback;
  if (value.supported === false || value.status === "unsupported")
    return "unavailable";
  if (value.presentation != null) {
    return ["embedded", "detached", "external", "unavailable"].includes(
      value.presentation,
    )
      ? value.presentation
      : "unavailable";
  }
  return value.supported === true ? "embedded" : fallback;
}
