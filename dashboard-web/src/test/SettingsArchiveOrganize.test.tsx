// @vitest-environment jsdom
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SettingsView } from "@/components/SettingsView";
import { getSettings, organizeArchive, pickArchiveRoot } from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

vi.mock("@/v2/Settings", () => ({
  useSettingsSectionActive: () => true,
  V2SettingsSurface: ({ children }: { children: ReactNode }) => (
    <div>{children}</div>
  ),
}));
vi.mock("@/components/JAccountConnections", () => ({
  JAccountConnections: () => null,
}));
vi.mock("@/components/CanvasReadingSettings", () => ({
  CanvasReadingSettings: () => null,
}));
vi.mock("@/components/TokenUsageDashboard", () => ({
  TokenUsageDashboard: () => null,
}));
vi.mock("@/components/AIExternalMCP", () => ({ AIExternalMCP: () => null }));
vi.mock("@/components/AppUpdateStatus", () => ({
  AppUpdateStatus: () => null,
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  getSettings: vi.fn(),
  organizeArchive: vi.fn(),
  pickArchiveRoot: vi.fn(),
}));

const settings = {
  archive_root: "/tmp/study",
  archive_root_ready: true,
  auto_download_current_term: true,
  organize_by_category: false,
  course_markdown_enabled: true,
  course_markdown_daily_calls: 0,
  mail_account: "",
  canvas_token_saved: true,
  mail_password_saved: false,
  cloud_token_saved: false,
  credential_storage_name: "本机凭据",
  credential_status_error: null,
  ai_enabled: true,
  ai_base_url: "https://models.sjtu.edu.cn/api/v1",
  ai_model: "deepseek-chat",
  ai_key_saved: true,
  ai_chat_send_shortcut: "enter",
  ai_reply_language: "auto",
  ai_attachment_context_budget: "balanced",
  ai_auto_open_activity: true,
  ai_code_line_numbers: false,
  theme_mode: "system",
} as SettingsStatus;
const result = {
  classified: 0,
  reused: 0,
  fallback: 0,
  moved: 12,
  unchanged: 4,
  failed: 0,
};
const progress = "正在整理资料并更新知识库… 请保持应用开启。";

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  vi.mocked(getSettings).mockResolvedValue(settings);
  vi.mocked(pickArchiveRoot).mockResolvedValue({ cancelled: false, settings });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("课程资料整理", () => {
  it("快速连续触发只发一次请求，长任务始终显示进度，完成后恢复按钮", async () => {
    let finish!: (value: typeof result) => void;
    vi.mocked(organizeArchive).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    const busy = vi.fn();
    const changed = vi.fn();
    render(<SettingsView onBusyChange={busy} onArchiveChanged={changed} />);
    const button = await screen.findByRole("button", {
      name: "按 Canvas 路径整理",
    });
    act(() => {
      button.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      button.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(organizeArchive).toHaveBeenCalledTimes(1);
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect(screen.getByText(progress).getAttribute("role")).toBe("status");
    expect(screen.queryByText(/正在等待.*锁/)).toBeNull();
    vi.useFakeTimers();
    act(() => {
      vi.advanceTimersByTime(20_000);
    });
    expect(screen.getByText(progress)).toBeTruthy();
    expect(busy).toHaveBeenLastCalledWith(true);
    vi.useRealTimers();
    await act(async () => {
      finish(result);
    });
    await screen.findByText("整理完成：移动 12，失败 0。");
    expect(screen.queryByText(progress)).toBeNull();
    expect(button.getAttribute("aria-busy")).toBeNull();
    expect((button as HTMLButtonElement).disabled).toBe(false);
    expect(busy).toHaveBeenLastCalledWith(false);
    expect(changed).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "选择目录" }));
    await waitFor(() => expect(pickArchiveRoot).toHaveBeenCalledTimes(1));
  });

  it("完成通知只有计数和待核对摘要，不拼接知识库详情", async () => {
    const detail = "某课程知识稿路径无法迁移，需要核对文件位置。".repeat(30);
    vi.mocked(organizeArchive).mockResolvedValue({
      ...result,
      failed: 2,
      knowledge_migrated: 99,
      knowledge_issues: [detail],
    });
    render(<SettingsView />);
    fireEvent.click(
      await screen.findByRole("button", { name: "按 Canvas 路径整理" }),
    );
    const summary = await screen.findByText(
      "整理完成：移动 12，失败 2；知识库需核对。",
    );
    expect(summary.textContent?.length).toBeLessThan(60);
    expect(screen.queryByText(detail)).toBeNull();
    expect(screen.queryByText(/知识稿路径更新 99/)).toBeNull();
  });

  it("保留后端安全错误并清除进度，失败后能重新整理", async () => {
    const message = "知识库更新未完成，请稍后重试。";
    vi.mocked(organizeArchive)
      .mockRejectedValueOnce(new Error(message))
      .mockResolvedValueOnce(result);
    const changed = vi.fn();
    render(<SettingsView onArchiveChanged={changed} />);
    const button = await screen.findByRole("button", {
      name: "按 Canvas 路径整理",
    });
    fireEvent.click(button);
    await screen.findByText(message);
    expect(screen.queryByText(progress)).toBeNull();
    expect(button.getAttribute("aria-busy")).toBeNull();
    expect((button as HTMLButtonElement).disabled).toBe(false);
    expect(changed).not.toHaveBeenCalled();
    fireEvent.click(button);
    await screen.findByText("整理完成：移动 12，失败 0。");
    expect(organizeArchive).toHaveBeenCalledTimes(2);
    expect(changed).toHaveBeenCalledTimes(1);
  });
});
