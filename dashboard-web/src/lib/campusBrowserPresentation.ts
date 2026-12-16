export type CampusBrowserPresentation =
  | "embedded"
  | "detached"
  | "external"
  | "unavailable";

export type CampusBrowserCapability = {
  supported?: boolean;
  presentation?: CampusBrowserPresentation;
};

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
