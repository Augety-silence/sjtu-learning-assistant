// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SettingsView } from "@/components/SettingsView";
import {
  connectCanvasWeb,
  getSettings,
  invoke,
  saveCredential,
  updateSettings,
} from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/lib/api", () => ({
  invoke: vi.fn().mockResolvedValue({ items: [] }),
  authorizeUnifiedKeychain: vi.fn(),
  getProviderUsage: vi.fn(async () => ({
    periods: { today: { calls: 0, metrics: {} } },
  })),
  getRecordingASRStatus: vi.fn(async () => ({ enabled: false, paused: true })),
  getRecordingASRJobs: vi.fn(async () => ({ items: [] })),
  checkForUpdates: vi.fn(),
  connectCanvasWeb: vi.fn(),
  getSettings: vi.fn(),
  openExternal: vi.fn(),
  organizeArchive: vi.fn(),
  pickArchiveRoot: vi.fn(),
  saveCredential: vi.fn(),
  deleteCredential: vi.fn(),
  exportDebugBundle: vi.fn(),
  testAiConnection: vi.fn(),
  transcribeSelectedAudio: vi.fn(),
  updateSettings: vi.fn(),
}));

const status: SettingsStatus = {
  course_markdown_enabled: false,
  course_markdown_daily_calls: 100,
  archive_root_ready: true,
  archive_root: "/tmp/SJTU Study",
  auto_download_current_term: true,
  organize_by_category: true,
  mail_account: "",
  canvas_token_saved: false,
  mail_password_saved: false,
  cloud_token_saved: false,
  credential_storage_name: "Windows Credential Manager",
  credential_status_error: null,
  ai_enabled: false,
  ai_base_url: "https://models.sjtu.edu.cn/api/v1",
  ai_model: "deepseek-chat",
  ai_key_saved: false,
  ai_chat_send_shortcut: "enter",
  ai_reply_language: "auto",
  ai_attachment_context_budget: "balanced",
  ai_auto_open_activity: true,
  ai_code_line_numbers: false,
  theme_mode: "system",
};

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.mocked(getSettings).mockResolvedValue(status);
  vi.mocked(invoke).mockResolvedValue({
    supported: true,
    presentation: "embedded",
    states: [],
    phase: "key_missing",
    saved: false,
    canvas_connection: { status: "needs_login", site: "canvas" },
  } as never);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("真实校园浏览器失败后恢复配置", () => {
  it.each(["unsupported", "bridge_failed"])(
    "%s恢复令牌草稿并释放动作锁，不完成配置",
    async (failure) => {
      const busy = vi.fn();
      const configured = vi.fn();
      if (failure === "unsupported") {
        vi.mocked(connectCanvasWeb).mockResolvedValue({
          status: "unsupported",
          site: "canvas",
          supported: false,
          presentation: "unavailable",
        });
        vi.mocked(invoke).mockResolvedValue({
          supported: false,
          presentation: "unavailable",
          states: [],
        } as never);
      } else {
        vi.mocked(connectCanvasWeb).mockRejectedValue(
          new Error("校园网页初始化失败"),
        );
      }
      render(
        <SettingsView
          guidedConfiguration="canvas"
          onBusyChange={busy}
          onConfigured={configured}
        />,
      );
      fireEvent.change(await screen.findByLabelText("Canvas 令牌"), {
        target: { value: "recovery-draft-fixture" },
      });
      fireEvent.click(screen.getByRole("button", { name: "使用本机登录" }));
      await waitFor(() => {
        expect(screen.queryByLabelText("官方校园网页")).toBeNull();
        expect(
          screen.queryByRole("region", { name: "2/4 · Canvas 课程" }),
        ).toBeNull();
        expect(screen.getByLabelText("Canvas 令牌")).toHaveProperty(
          "value",
          "recovery-draft-fixture",
        );
        expect(busy).toHaveBeenLastCalledWith(false);
      });
      expect(configured).not.toHaveBeenCalled();
      expect(saveCredential).not.toHaveBeenCalled();
      expect(updateSettings).not.toHaveBeenCalled();
      expect(
        screen.getByRole("button", { name: "使用本机登录" }),
      ).toHaveProperty("disabled", false);
      if (failure === "bridge_failed")
        await screen.findByText("校园网页初始化失败");
      else
        expect(invoke).not.toHaveBeenCalledWith(
          "campus_web_mount",
          expect.anything(),
        );
    },
  );

  it("原生挂载失败恢复手动输入，可再次打开后返回且保留草稿", async () => {
    const busy = vi.fn();
    const configured = vi.fn();
    let broken = true;
    vi.mocked(invoke).mockImplementation(async (action, args) => {
      if (action === "campus_web_mount" && args?.visible && broken)
        throw new Error("校园原生网页挂载失败");
      return { supported: true, presentation: "embedded", states: [] } as never;
    });
    render(
      <SettingsView
        guidedConfiguration="canvas"
        onBusyChange={busy}
        onConfigured={configured}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Canvas 令牌"), {
      target: { value: "mount-recovery-draft" },
    });
    fireEvent.click(screen.getByRole("button", { name: "打开账户设置" }));
    await screen.findByText("校园原生网页挂载失败");
    expect(screen.queryByLabelText("官方校园网页")).toBeNull();
    expect(screen.getByLabelText("Canvas 令牌")).toHaveProperty(
      "value",
      "mount-recovery-draft",
    );
    await waitFor(() => expect(busy).toHaveBeenLastCalledWith(false));
    expect(configured).not.toHaveBeenCalled();
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "打开账户设置" }));
    await waitFor(() =>
      expect(screen.getByLabelText("官方校园网页")).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("button", { name: "返回配置" }));
    expect(screen.getByLabelText("Canvas 令牌")).toHaveProperty(
      "value",
      "mount-recovery-draft",
    );
    await waitFor(() => expect(busy).toHaveBeenLastCalledWith(false));
    expect(saveCredential).not.toHaveBeenCalled();
  });

  it("学校申请打开失败恢复AI配置并显示失败原因，不推进引导", async () => {
    const busy = vi.fn();
    const configured = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_web_navigate")
        throw new Error("学校官方网页无法打开");
      return {
        supported: true,
        states: [],
        phase: "key_missing",
        saved: false,
      } as never;
    });
    render(
      <SettingsView
        guidedConfiguration="ai"
        onBusyChange={busy}
        onConfigured={configured}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "打开申请" }));
    await screen.findByRole("alert", { name: "" });
    expect(screen.getByText("学校官方网页无法打开")).toBeTruthy();
    expect(screen.queryByLabelText("官方校园网页")).toBeNull();
    expect(screen.getByRole("region", { name: "AI 模型 配置" })).toBeTruthy();
    await waitFor(() => expect(busy).toHaveBeenLastCalledWith(false));
    expect(configured).not.toHaveBeenCalled();
    expect(saveCredential).not.toHaveBeenCalled();
  });
});
