export const aiWebsites = [
  { id: "drive", label: "交大云盘" },
  { id: "questionnaire", label: "交大问卷" },
  { id: "canvas", label: "Canvas" },
  { id: "mail", label: "交大邮箱" },
  { id: "community", label: "水源社区" },
] as const;
export type AIWebsiteId = (typeof aiWebsites)[number]["id"];
export type AIWebsiteRequest = {
  site: AIWebsiteId;
  profile: "default" | "secondary";
};
export const aiWebsiteEvent = "sjtu-open-ai-website";
const requestKey = "sjtu.ai.pending-website";
export function isAIWebsiteRequest(value: unknown): value is AIWebsiteRequest {
  if (!value || typeof value !== "object") return false;
  const request = value as Partial<AIWebsiteRequest>;
  return (
    aiWebsites.some((website) => website.id === request.site) &&
    (request.profile === "default" || request.profile === "secondary")
  );
}
export function queueAIWebsite(
  site: AIWebsiteId,
  profile: "default" | "secondary" = "default",
) {
  const request = { site, profile };
  sessionStorage.setItem(requestKey, JSON.stringify(request));
  return request;
}
export function takeAIWebsite(): AIWebsiteRequest | null {
  const raw = sessionStorage.getItem(requestKey);
  sessionStorage.removeItem(requestKey);
  if (!raw) return null;
  try {
    const value: unknown = JSON.parse(raw);
    return isAIWebsiteRequest(value) ? value : null;
  } catch {
    return null;
  }
}
export function requestAIWebsite(
  site: AIWebsiteId,
  profile: "default" | "secondary" = "default",
) {
  window.dispatchEvent(
    new CustomEvent(aiWebsiteEvent, { detail: queueAIWebsite(site, profile) }),
  );
}
