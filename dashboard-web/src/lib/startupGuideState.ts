export const STARTUP_GUIDE_KEY = "sjtu.startup-guide.v1";
export interface StartupGuideState {
  status: "active" | "later" | "completed";
  step: number;
}
let memoryState: StartupGuideState | null = null;

/** 仅存界面进度，不存账号、目录或凭据。 */
export function readStartupGuideState(): StartupGuideState | null {
  try {
    const value = JSON.parse(localStorage.getItem(STARTUP_GUIDE_KEY) || "null");
    if (
      value &&
      ["active", "later", "completed"].includes(value.status) &&
      Number.isInteger(value.step) &&
      value.step >= 1 &&
      value.step <= 7
    ) {
      return { status: value.status, step: value.step };
    }
    return null;
  } catch {
    return memoryState;
  }
}
export function saveStartupGuideState(value: StartupGuideState): void {
  memoryState = value;
  try {
    localStorage.setItem(STARTUP_GUIDE_KEY, JSON.stringify(value));
  } catch {
    /* 存储受限时当前窗口仍可继续使用。 */
  }
}
