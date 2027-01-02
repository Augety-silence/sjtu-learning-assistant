export const aiWebsites = [
  { id: "canvas", label: "Canvas" },
  { id: "mail", label: "交大邮箱" },
  { id: "drive", label: "交大云盘" },
  { id: "portal", label: "交我办" },
  { id: "teaching", label: "教学信息服务网" },
  { id: "questionnaire", label: "交大问卷" },
  { id: "community", label: "水源社区" },
  { id: "transcribe", label: "交大转录" },
  { id: "library", label: "图书馆馆藏" },
  { id: "library_seat", label: "图书馆座位" },
  { id: "library_space", label: "图书馆空间" },
  { id: "meeting", label: "学生中心会议室" },
  { id: "web", label: "网页" },
] as const;
export const DEFAULT_BROWSER_SITE = "drive" as const;
const transientFacilitySites = new Set<string>([
  "library_seat",
  "library_space",
  "meeting",
]);
export function isTransientFacilitySite(site: string): boolean {
  return transientFacilitySites.has(site);
}
export type AIWebsiteId = (typeof aiWebsites)[number]["id"];
export type AIWebsiteRequest = {
  site: AIWebsiteId;
  profile: "default" | "secondary";
};
export const aiWebsiteEvent = "sjtu-open-ai-website";
export const campusBrowserEvent = "sjtu-open-ai-browser";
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
  if (!isAIWebsiteRequest(request)) return null;
  try {
    sessionStorage.setItem(requestKey, JSON.stringify(request));
  } catch {
    // 事件仍可直接把请求交给当前窗口。
  }
  return request;
}
export function takeAIWebsite(): AIWebsiteRequest | null {
  try {
    const raw = sessionStorage.getItem(requestKey);
    sessionStorage.removeItem(requestKey);
    if (!raw) return null;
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
  const request = queueAIWebsite(site, profile);
  if (!request) return;
  window.dispatchEvent(new CustomEvent(aiWebsiteEvent, { detail: request }));
}
export function requestCampusBrowser() {
  window.dispatchEvent(new Event(campusBrowserEvent));
}
