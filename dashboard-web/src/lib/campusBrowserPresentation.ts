export type CampusBrowserPresentation =
  | "embedded"
  | "detached"
  | "external"
  | "unavailable";

export type CampusBrowserContext = {
  profile?: string;
  site?: string;
  context?: string;
  placement?: string;
  surface_mode?: "window" | "embedded" | "hidden";
  visibility?: "visible" | "hidden";
  background_only?: boolean;
  presentation?: CampusBrowserPresentation;
  phase?: string;
};

export type CampusBrowserCapability = {
  supported?: boolean;
  status?: string;
  presentation?: CampusBrowserPresentation;
  states?: CampusBrowserContext[];
  contexts?: CampusBrowserContext[];
  foreground?: Record<string, string>;
};

export function campusBrowserContextState(
  value: CampusBrowserCapability | null | undefined,
  profile: string,
  site?: string,
) {
  if (site && Array.isArray(value?.contexts))
    return value.contexts.find(
      (item) => item?.profile === profile && item.site === site,
    );
  return Array.isArray(value?.states)
    ? value.states.find(
        (item) =>
          item?.profile === profile &&
          (!site || item.site == null || item.site === site),
      )
    : undefined;
}

export const campusPresentationEvent = "sjtu-campus-presentation";
const windowProfiles = new Set<string>();
export const browserWindowRequested = (profile: string, site?: string) =>
  windowProfiles.has(profile) ||
  (site
    ? windowProfiles.has(`${profile}:${site}`)
    : [...windowProfiles].some((key) => key.startsWith(`${profile}:`)));
export function setBrowserWindowRequested(
  profile: string,
  detached: boolean,
  site?: string,
) {
  const key = site ? `${profile}:${site}` : profile;
  if (windowProfiles.has(key) === detached) return;
  if (detached) windowProfiles.add(key);
  else windowProfiles.delete(key);
  window.dispatchEvent(
    new CustomEvent(campusPresentationEvent, {
      detail: { profile, site, detached },
    }),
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
  site?: string,
): CampusBrowserPresentation | null {
  if (value?.supported === false || value?.status === "unsupported")
    return "unavailable";
  if (useRequestedMode && browserWindowRequested(profile, site))
    return "detached";
  const state = campusBrowserContextState(value, profile, site);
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
