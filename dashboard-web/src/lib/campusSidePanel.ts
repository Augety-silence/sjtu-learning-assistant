import { createContext, useContext } from "react";
import { requestCampusBrowser } from "@/lib/aiWebsiteNavigation";

export type CampusSideTab = "browser" | "community" | "facilities";
export const CampusSidePanelContext = createContext({
  open: false,
  browserOpen: false,
  close: () => {},
  openBrowser: requestCampusBrowser,
  toggleBrowser: requestCampusBrowser,
});
export function useCampusSidePanel() {
  return useContext(CampusSidePanelContext);
}
export function readCampusStorage(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
export function writeCampusStorage(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // 内存状态继续工作；存储不可用不会阻止打开或调整侧栏。
  }
}
export function campusPanelBounds(viewport: number) {
  const available = Math.max(1, Number.isFinite(viewport) ? viewport : 1024);
  const max = Math.max(
    1,
    available < 1000 ? available - 24 : Math.min(900, available - 720),
  );
  return { min: Math.min(320, max), max };
}
export function clampCampusPanelWidth(width: number, viewport: number) {
  const { min, max } = campusPanelBounds(viewport);
  return Math.round(
    Math.min(
      max,
      Math.max(min, Number.isFinite(width) && width > 0 ? width : 500),
    ),
  );
}
