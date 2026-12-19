export const facilityMonitorEvent = "sjtu-open-facilities";
const pending = "sjtu.ai.pending-facilities";
export function requestFacilities() {
  try {
    sessionStorage.setItem(pending, "true");
  } catch {
    // 当前窗口仍通过事件接收请求。
  }
  window.dispatchEvent(new Event(facilityMonitorEvent));
}
export function takeFacilitiesRequest() {
  try {
    const requested = sessionStorage.getItem(pending) === "true";
    sessionStorage.removeItem(pending);
    return requested;
  } catch {
    return false;
  }
}
