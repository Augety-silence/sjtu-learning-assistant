const REQUEST_KEY = "sjtu.settings.school-model-setup";
let pending = false;
const CANVAS_REQUEST_KEY = "sjtu.settings.canvas-setup";
let canvasPending = false;

/** 仅记录一次页面定位意图，不修改账号、密钥或模型偏好。 */
export function requestSchoolModelSetup(): void {
  pending = true;
  canvasPending = false;
  try {
    sessionStorage.removeItem(CANVAS_REQUEST_KEY);
    sessionStorage.setItem(REQUEST_KEY, "school");
  } catch {
    // 禁用浏览器存储时仍可在当前 App 内完成页面切换。
  }
}

export function takeSchoolModelSetupRequest(): boolean {
  let requested = pending;
  pending = false;
  try {
    requested ||= sessionStorage.getItem(REQUEST_KEY) === "school";
    sessionStorage.removeItem(REQUEST_KEY);
  } catch {
    // 当前进程的页面意图不依赖持久化能力。
  }
  return requested;
}

/** 为课程连接记录一次界面目标，不创建学校令牌。 */
export function requestCanvasSetup(): void {
  canvasPending = true;
  pending = false;
  try {
    sessionStorage.removeItem(REQUEST_KEY);
    sessionStorage.setItem(CANVAS_REQUEST_KEY, "canvas");
  } catch {
    // 无存储时使用当前进程的界面目标。
  }
}

export function takeCanvasSetupRequest(): boolean {
  let requested = canvasPending;
  canvasPending = false;
  try {
    requested ||= sessionStorage.getItem(CANVAS_REQUEST_KEY) === "canvas";
    sessionStorage.removeItem(CANVAS_REQUEST_KEY);
  } catch {
    // 当前进程的页面目标仍可使用。
  }
  return requested;
}
