export const STARTUP_GUIDE_KEY = "sjtu.startup-guide.v2";
export const LEGACY_STARTUP_GUIDE_KEY = "sjtu.startup-guide.v1";
export interface StartupGuideState {
  status: "active" | "later" | "completed";
  step: number;
}
let memoryState: StartupGuideState | null = null;
function validState(
  value: unknown,
  maxStep: number,
): value is StartupGuideState {
  if (!value || typeof value !== "object") return false;
  const state = value as Partial<StartupGuideState>;
  return (
    ["active", "later", "completed"].includes(state.status ?? "") &&
    Number.isInteger(state.step) &&
    Number(state.step) >= 1 &&
    Number(state.step) <= maxStep &&
    (maxStep !== 4 || state.status !== "completed" || state.step === 4)
  );
}

/** 仅保存四步界面进度；连接验证始终从后端读取。 */
export function readStartupGuideState(): StartupGuideState | null {
  try {
    const raw = localStorage.getItem(STARTUP_GUIDE_KEY);
    if (raw !== null) {
      const value: unknown = JSON.parse(raw);
      return validState(value, 4)
        ? { status: value.status, step: value.step }
        : null;
    }
    const legacy: unknown = JSON.parse(
      localStorage.getItem(LEGACY_STARTUP_GUIDE_KEY) || "null",
    );
    if (!validState(legacy, 7)) return null;
    const migrated: StartupGuideState = {
      status: legacy.status === "later" ? "later" : "active",
      step: 1,
    };
    saveStartupGuideState(migrated);
    return migrated;
  } catch {
    return memoryState;
  }
}
export function saveStartupGuideState(value: StartupGuideState): void {
  if (!validState(value, 4)) return;
  const next = { status: value.status, step: value.step };
  memoryState = next;
  try {
    localStorage.setItem(STARTUP_GUIDE_KEY, JSON.stringify(next));
  } catch {
    /* 存储受限时当前窗口仍可继续配置。 */
  }
}
