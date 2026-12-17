// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SettingsView } from "@/components/SettingsView";
import { StartupGuide } from "@/components/StartupGuide";
import { getSettings, invoke, saveCredential, updateSettings } from "@/lib/api";
import { emptyOnboardingStatus, useOnboarding } from "@/lib/onboarding";
import type { SettingsStatus } from "@/lib/types";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  invoke: vi.fn(),
  getSettings: vi.fn(),
  saveCredential: vi.fn(),
  updateSettings: vi.fn(),
}));
vi.mock("@/v2/Settings", () => ({
  useSettingsSectionActive: () => true,
  V2SettingsSurface: ({ children }: { children: React.ReactNode }) => children,
}));

const settings: SettingsStatus = {
  course_markdown_enabled: false,
  course_markdown_daily_calls: 100,
  archive_root_ready: true,
  archive_root: "/tmp/SJTU Study",
  auto_download_current_term: true,
  organize_by_category: true,
  mail_account: "",
  canvas_token_saved: true,
  mail_password_saved: false,
  cloud_token_saved: false,
  credential_storage_name: "本机加密配置文件",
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
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  vi.mocked(getSettings).mockResolvedValue(settings);
});
afterEach(cleanup);

describe("引导复用已保存的 Canvas 配置", () => {
  it("留空保留已有令牌并请求验证，不再次写入或声称保存成功", async () => {
    const configured = vi.fn();
    render(
      <SettingsView guidedConfiguration="canvas" onConfigured={configured} />,
    );
    const reuse = await screen.findByRole("button", {
      name: "使用已保存配置并验证",
    });
    expect(screen.getByLabelText("Canvas 令牌")).toHaveProperty("value", "");
    expect(reuse).toHaveProperty("disabled", false);
    fireEvent.click(reuse);
    await waitFor(() => expect(configured).toHaveBeenCalledWith("canvas"));
    expect(saveCredential).not.toHaveBeenCalled();
    expect(updateSettings).not.toHaveBeenCalled();
    expect(screen.queryByText(/配置已保存。连接验证结果显示/)).toBeNull();
  });

  it("输入新令牌时仍明确保存，不把替换当作复用", async () => {
    const configured = vi.fn();
    vi.mocked(saveCredential).mockResolvedValue(settings);
    render(
      <SettingsView guidedConfiguration="canvas" onConfigured={configured} />,
    );
    const input = await screen.findByLabelText("Canvas 令牌");
    fireEvent.change(input, { target: { value: "replacement-fixture-token" } });
    fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
    await waitFor(() => expect(configured).toHaveBeenCalledWith("canvas"));
    expect(saveCredential).toHaveBeenCalledExactlyOnceWith(
      "canvas",
      "replacement-fixture-token",
    );
    expect(input).toHaveProperty("value", "");
  });

  it("未保存凭据时空白提交仍被禁止", async () => {
    vi.mocked(getSettings).mockResolvedValue({
      ...settings,
      canvas_token_saved: false,
    });
    render(<SettingsView guidedConfiguration="canvas" />);
    const save = await screen.findByRole("button", { name: "保存配置" });
    expect(save).toHaveProperty("disabled", true);
    expect(
      screen.queryByRole("button", { name: "使用已保存配置并验证" }),
    ).toBeNull();
  });

  it("复用后只有真实课程验证通过才解锁下一步，失败保持原配置", async () => {
    const initial = emptyOnboardingStatus();
    initial.checks.browser = {
      verified: true,
      status: "verified",
      message: "校园登录已验证",
    };
    let finish!: (value: unknown) => void;
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "onboarding_verify"
        ? ((await new Promise<unknown>((resolve) => {
            finish = resolve;
          })) as never)
        : (initial as never),
    );
    function Guide() {
      const onboarding = useOnboarding();
      return (
        <StartupGuide
          initialStep={2}
          verification={onboarding.verification}
          checking={onboarding.checking}
          actionBusy={onboarding.loading}
          onStepChange={vi.fn()}
          onDismiss={vi.fn()}
          onComplete={vi.fn()}
          content={
            <SettingsView
              guidedConfiguration="canvas"
              onConfigured={(target) => void onboarding.verify(target)}
            />
          }
        />
      );
    }
    render(<Guide />);
    fireEvent.click(
      await screen.findByRole("button", { name: "使用已保存配置并验证" }),
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("onboarding_verify", {
        target: "canvas",
      }),
    );
    expect(screen.getByRole("button", { name: "下一步" })).toHaveProperty(
      "disabled",
      true,
    );
    const failed = {
      ...initial,
      checks: {
        ...initial.checks,
        canvas: {
          verified: false,
          status: "invalid_token",
          message: "令牌已过期",
        },
      },
    };
    await act(async () => {
      finish(failed);
    });
    expect(screen.getByRole("button", { name: "下一步" })).toHaveProperty(
      "disabled",
      true,
    );
    fireEvent.click(
      screen.getByRole("button", { name: "使用已保存配置并验证" }),
    );
    await waitFor(() =>
      expect(
        vi
          .mocked(invoke)
          .mock.calls.filter(([action]) => action === "onboarding_verify"),
      ).toHaveLength(2),
    );
    const verified = {
      ...initial,
      checks: {
        ...initial.checks,
        canvas: { verified: true, status: "verified", message: "课程读取通过" },
      },
    };
    await act(async () => {
      finish(verified);
    });
    expect(screen.getByRole("button", { name: "下一步" })).toHaveProperty(
      "disabled",
      false,
    );
    expect(saveCredential).not.toHaveBeenCalled();
  });
});
