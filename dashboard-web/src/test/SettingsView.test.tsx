// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SettingsView } from "@/components/SettingsView";
import {
  authorizeUnifiedKeychain,
  checkForUpdates,
  connectCanvasWeb,
  deleteCredential,
  exportDebugBundle,
  getSettings,
  openExternal,
  organizeArchive,
  pickArchiveRoot,
  saveCredential,
  testAiConnection,
  transcribeSelectedAudio,
  updateSettings,
} from "@/lib/api";
import {
  requestCanvasSetup,
  requestSchoolModelSetup,
} from "@/lib/schoolModelSetup";
import type { SettingsStatus } from "@/lib/types";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@/test/render";

vi.mock("@/components/CampusBrowserScreen", () => ({
  CampusBrowserScreen: ({
    site,
    url,
    title,
    inline,
    backLabel,
    preserveSession,
    headerContent,
    onClose,
  }: {
    site?: string;
    url?: string;
    title?: string;
    inline?: boolean;
    backLabel?: string;
    preserveSession?: boolean;
    headerContent?: React.ReactNode;
    onClose: () => void;
  }) => (
    <section
      aria-label={title}
      data-testid="configuration-browser"
      data-site={site}
      data-url={url}
      data-inline={String(Boolean(inline))}
      data-preserve-session={String(Boolean(preserveSession))}
    >
      {headerContent}
      <button onClick={onClose}>{backLabel}</button>
    </section>
  ),
}));

vi.mock("@/v2/Settings", () => ({
  useSettingsSectionActive: () => true,
  V2SettingsSurface: ({
    children,
    initialSection,
  }: {
    children: React.ReactNode;
    initialSection?: string;
  }) => (
    <div
      className="section-stack settings-page"
      data-initial-section={initialSection}
      data-content-reveal="ready"
      style={{ "--content-reveal-duration": "420ms" } as React.CSSProperties}
    >
      {children}
    </div>
  ),
}));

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

describe("SettingsView", () => {
  it("致远一号收进AI配置，切换方式不写入设置，自定义仍保留URL和Key", async () => {
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    expect(screen.queryByRole("button", { name: "连接模型" })).toBeNull();
    fireEvent.click(buttons[1]);
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Base URL")).toBeTruthy();
    fireEvent.mouseDown(within(dialog).getByRole("tab", { name: "致远一号" }), {
      button: 0,
      ctrlKey: false,
    });
    await within(dialog).findByRole("button", { name: "连接模型" });
    expect(within(dialog).queryByText("Base URL")).toBeNull();
    expect(dialog.querySelector("input[type=password]")).toBeNull();
    expect(updateSettings).not.toHaveBeenCalled();
    fireEvent.mouseDown(
      within(dialog).getByRole("tab", { name: "自定义 API" }),
      { button: 0, ctrlKey: false },
    );
    expect(await within(dialog).findByText("Base URL")).toBeTruthy();
    expect(within(dialog).getByText("API Key")).toBeTruthy();
    expect(updateSettings).not.toHaveBeenCalled();
  });

  it("本机配置显示迁移状态，点击一次连接且不收集系统密码", async () => {
    vi.mocked(getSettings).mockResolvedValueOnce({
      ...status,
      unified_keychain: {
        supported: true,
        state: "migration_required",
        message: "旧凭据需要首次迁移。",
        pending: 2,
      },
    });
    let finish!: (value: SettingsStatus) => void;
    vi.mocked(authorizeUnifiedKeychain).mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    render(<SettingsView />);
    const button = await screen.findByRole("button", { name: "迁移旧配置" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(authorizeUnifiedKeychain).toHaveBeenCalledTimes(1);
    expect(button.hasAttribute("disabled")).toBe(true);
    expect(
      window.document.querySelector(
        '.settings-keychain-status input[type="password"]',
      ),
    ).toBeNull();
    finish({
      ...status,
      unified_keychain: {
        supported: true,
        state: "ready",
        message: "本机配置可用。",
        pending: 0,
      },
    });
    const section = window.document.querySelector(
      ".settings-keychain-status",
    ) as HTMLElement;
    expect(await within(section).findByText("本机配置可用。")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "重试连接" }).hasAttribute("disabled"),
    ).toBe(false);
  });
  it("语音统一到账户与连接，仅在修改配置浮层中展示接口", async () => {
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    expect(screen.queryByRole("button", { name: "保存语音配置" })).toBeNull();
    fireEvent.click(buttons[2]);
    expect(screen.getByRole("dialog", { name: "语音识别配置" })).toBeTruthy();
    expect(
      screen
        .getByRole("tab", { name: "自定义 API" })
        .getAttribute("aria-selected"),
    ).toBe("true");
    expect(
      screen.getByRole("dialog", { name: "语音识别配置" }).parentElement
        ?.dataset.stableFrame,
    ).toBe("true");
    expect(screen.getByText("AI 对话语音输入")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "关闭配置窗口" }));
    fireEvent.click(buttons[1]);
    expect(screen.queryByRole("tab", { name: "语音识别" })).toBeNull();
    expect(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "保存配置",
      }),
    ).toBeTruthy();
  });
  it("保存语音配置使用独立密钥", async () => {
    vi.mocked(saveCredential).mockResolvedValue({
      ...status,
      asr_key_saved: true,
    });
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    fireEvent.click(buttons[2]);
    fireEvent.change(screen.getByLabelText("语音识别 API Key"), {
      target: { value: "synthetic-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存语音配置" }));
    await waitFor(() =>
      expect(saveCredential).toHaveBeenCalledWith("asr", "synthetic-key"),
    );
    expect(saveCredential).not.toHaveBeenCalledWith("ai", "synthetic-key");
  });

  it("语音保存失败展示错误并保留输入，不错误调用识别或保存聊天密钥", async () => {
    vi.mocked(saveCredential).mockRejectedValueOnce(
      new Error("Keychain -25308"),
    );
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    fireEvent.click(buttons[2]);
    fireEvent.change(screen.getByLabelText("语音识别 API Key"), {
      target: { value: "synthetic-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存语音配置" }));
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "Keychain -25308",
    );
    expect(
      (screen.getByLabelText("语音识别 API Key") as HTMLInputElement).value,
    ).toBe("synthetic-key");
    expect(transcribeSelectedAudio).not.toHaveBeenCalled();
  });

  it("设置读取完成后显现正文，使用较长的淡入时长", async () => {
    let finish: ((value: SettingsStatus) => void) | undefined;
    vi.mocked(getSettings).mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    const { container } = render(<SettingsView />);
    expect(screen.getByText("正在读取系统设置…")).toBeTruthy();
    finish?.(status);
    await screen.findAllByRole("button", { name: "修改配置" });
    const root = container.querySelector(".settings-page") as HTMLElement;
    expect(root.getAttribute("data-content-reveal")).toBe("ready");
    expect(root.style.getPropertyValue("--content-reveal-duration")).toBe(
      "420ms",
    );
  });

  afterEach(cleanup);
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    vi.mocked(getSettings).mockResolvedValue({
      ...status,
      ai_base_url: "https://custom.example.test/v1",
    });
    vi.mocked(openExternal).mockResolvedValue({ status: "opened" });
    vi.mocked(updateSettings).mockImplementation(async (changes) => ({
      ...status,
      ...changes,
    }));
    vi.mocked(saveCredential).mockResolvedValue(status);
    vi.mocked(deleteCredential).mockResolvedValue(status);
    vi.mocked(exportDebugBundle).mockResolvedValue({
      status: "created",
      filename: "debug.zip",
      size: 1,
      entry_count: 3,
    });
    vi.mocked(testAiConnection).mockResolvedValue({
      ok: true,
      model: "deepseek-chat",
      category: "courseware",
    });
    vi.mocked(pickArchiveRoot).mockResolvedValue({
      cancelled: false,
      settings: { ...status, archive_root: "/tmp/archive" },
    });
    vi.mocked(organizeArchive).mockResolvedValue({
      classified: 2,
      reused: 1,
      fallback: 0,
      moved: 2,
      unchanged: 1,
      failed: 0,
    });
  });

  it("shows all theme modes and applies a saved selection", async () => {
    const onThemeModeChange = vi.fn();
    render(<SettingsView onThemeModeChange={onThemeModeChange} />);

    const system = await screen.findByRole("radio", { name: /跟随系统/ });
    expect((system as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: /深色/ }));

    await waitFor(() =>
      expect(updateSettings).toHaveBeenCalledWith({ theme_mode: "dark" }),
    );
    expect(onThemeModeChange).toHaveBeenLastCalledWith("dark");
  });

  it("groups all connection configuration and opens an edit dialog", async () => {
    render(<SettingsView />);
    expect(await screen.findByText(status.archive_root)).toBeTruthy();
    expect(screen.getByText("Canvas")).toBeTruthy();
    expect(screen.queryByText("交大邮箱")).toBeNull();
    expect(screen.queryByText("交大云盘")).toBeNull();
    expect(screen.getByText("统一交大登录")).toBeTruthy();
    expect(screen.getByText("AI 模型")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "打开连接配置指南" }));
    expect(openExternal).toHaveBeenCalledWith(
      "https://my.feishu.cn/wiki/S1RywYx2gilgEtkOne0cTsqpnzd",
    );
    const buttons = screen.getAllByRole("button", { name: "修改配置" });
    fireEvent.click(buttons[0]);
    expect(screen.getByRole("dialog", { name: "Canvas 配置" })).toBeTruthy();
    expect(screen.getByLabelText("Canvas 令牌")).toBeTruthy();
  });

  it("disables configuration dialogs while a long-running task is active", async () => {
    vi.mocked(organizeArchive).mockReturnValueOnce(
      new Promise<never>(() => undefined),
    );
    render(<SettingsView />);
    await screen.findAllByRole("button", { name: "修改配置" });

    fireEvent.click(screen.getByRole("button", { name: "AI 归档分类/整理" }));

    await waitFor(() =>
      expect(
        screen
          .getAllByRole("button", { name: "修改配置" })
          .every((button) => (button as HTMLButtonElement).disabled),
      ).toBe(true),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("traps focus, closes with Escape, and restores the edit trigger", async () => {
    render(<SettingsView />);
    const trigger = (
      await screen.findAllByRole("button", {
        name: "修改配置",
      })
    )[0];
    trigger.focus();
    fireEvent.click(trigger);

    const dialog = screen.getByRole("dialog", { name: "Canvas 配置" });
    expect(dialog.getAttribute("data-motion-surface")).toBe("modal");
    expect(dialog.parentElement?.getAttribute("data-motion-layer")).toBe(
      "modal",
    );
    expect(dialog.parentElement?.parentElement).toBe(document.body);
    expect(
      within(dialog).getByRole("button", { name: "取消" }).className,
    ).toContain("v2-button-ghost");
    const close = within(dialog).getByRole("button", {
      name: "关闭配置窗口",
    });
    await waitFor(() => expect(document.activeElement).toBe(close));

    fireEvent.change(within(dialog).getByLabelText("Canvas 令牌"), {
      target: { value: "test-token" },
    });
    const save = within(dialog).getByRole("button", { name: "保存配置" });
    save.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(close);
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(save);

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Canvas 配置" })).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(trigger));
  });

  it.each([
    [0, "Canvas 令牌"],
    [1, "API Key"],
  ])("凭据 %s 默认隐藏，可切换且取消后清空并重新隐藏", async (index, label) => {
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    fireEvent.click(buttons[index]);
    const input = screen.getByLabelText(label) as HTMLInputElement;
    expect(input.type).toBe("password");
    fireEvent.change(input, { target: { value: "test-only-value" } });
    const toggle = screen.getByRole("button", { name: "显示密码" });
    expect(toggle.getAttribute("type")).toBe("button");
    toggle.focus();
    expect(document.activeElement).toBe(toggle);
    fireEvent.click(toggle);
    expect(input.type).toBe("text");
    expect(input.value).toBe("test-only-value");
    expect(
      screen
        .getByRole("button", { name: "隐藏密码" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    expect(saveCredential).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "隐藏密码" }));
    expect(input.type).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: "显示密码" }));
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(buttons[index]);
    const reopened = screen.getByLabelText(label) as HTMLInputElement;
    expect(reopened.type).toBe("password");
    expect(reopened.value).toBe("");
  });

  it("保存失败也重新隐藏密码，不改变凭据草稿", async () => {
    vi.mocked(saveCredential).mockRejectedValueOnce(new Error("保存失败"));
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    fireEvent.click(buttons[0]);
    const input = screen.getByLabelText("Canvas 令牌") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "test-only-value" } });
    fireEvent.click(screen.getByRole("button", { name: "显示密码" }));
    fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
    await screen.findByText("保存失败");
    expect(input.type).toBe("password");
    expect(input.value).toBe("test-only-value");
  });

  it("更新检查失败时保留错误和官方发布页入口，重试清除旧状态", async () => {
    vi.mocked(checkForUpdates).mockRejectedValueOnce(
      new Error("GitHub 更新检查超时"),
    );
    render(<SettingsView />);
    fireEvent.click(await screen.findByRole("button", { name: "检查更新" }));
    expect(
      await screen.findByText("未能确认最新版本：GitHub 更新检查超时"),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "查看发布页" }));
    expect(openExternal).toHaveBeenCalledWith(
      "https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest",
    );
    vi.mocked(checkForUpdates).mockResolvedValueOnce({
      current_version: "1.8.9",
      latest_version: "1.8.9",
      update_available: false,
      release: {
        page_url:
          "https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v1.8.9",
        published_at: null,
        notes: "",
      },
      download_plan: null,
      automatic_install: false,
    });
    fireEvent.click(screen.getByRole("button", { name: "检查更新" }));
    expect(await screen.findByText("当前 1.8.9 · 最新 1.8.9")).toBeTruthy();
    expect(screen.queryByText(/未能确认最新版本/)).toBeNull();
  });

  it("exports a debug bundle with loading, success, cancel, and failure states", async () => {
    let finishExport:
      | ((value: Awaited<ReturnType<typeof exportDebugBundle>>) => void)
      | undefined;
    vi.mocked(exportDebugBundle).mockReturnValueOnce(
      new Promise<Awaited<ReturnType<typeof exportDebugBundle>>>((resolve) => {
        finishExport = resolve;
      }),
    );
    render(<SettingsView />);

    const button = await screen.findByRole("button", {
      name: "打包运行日志",
    });
    fireEvent.click(button);
    expect(await screen.findByText("正在打包已脱敏的运行日志…")).toBeTruthy();
    expect(button.getAttribute("aria-busy")).toBe("true");
    finishExport?.({
      status: "created",
      filename: "sjtu-learning-assistant-debug-20260930_160000.zip",
      size: 321,
      entry_count: 4,
    });
    expect(
      await screen.findByText(
        "调试包已保存：sjtu-learning-assistant-debug-20260930_160000.zip",
      ),
    ).toBeTruthy();
    await waitFor(() => expect(button.getAttribute("aria-busy")).toBeNull());

    vi.mocked(exportDebugBundle).mockResolvedValueOnce({ status: "cancelled" });
    fireEvent.click(button);
    expect(await screen.findByText("已取消保存调试包。")).toBeTruthy();

    vi.mocked(exportDebugBundle).mockRejectedValueOnce(
      new Error("调试包生成失败"),
    );
    fireEvent.click(button);
    expect(await screen.findByText("调试包生成失败")).toBeTruthy();
  });

  it("keeps archive controls available", async () => {
    const changed = vi.fn();
    render(<SettingsView onArchiveChanged={changed} />);
    fireEvent.click(await screen.findByRole("button", { name: "选择目录" }));
    expect(await screen.findByText("/tmp/archive")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "AI 归档分类/整理" }));
    await waitFor(() => expect(organizeArchive).toHaveBeenCalledOnce());
    expect(changed).toHaveBeenCalledOnce();
  });
});

describe("学校模型设置目标消费", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    vi.mocked(getSettings).mockResolvedValue(status);
  });
  afterEach(cleanup);
  it("无AIKey且学校接口时默认学校路线，手动本人密钥回退聚焦空输入", async () => {
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    fireEvent.click(buttons[1]);
    const dialog = screen.getByRole("dialog");
    await within(dialog).findByRole("button", { name: "打开申请" });
    expect(
      within(dialog)
        .getByRole("tab", { name: "致远一号" })
        .getAttribute("aria-selected"),
    ).toBe("true");
    fireEvent.click(within(dialog).getByRole("button", { name: "手动填写" }));
    const input = await within(dialog).findByPlaceholderText("粘贴 API Key");
    await waitFor(() => expect(document.activeElement).toBe(input));
    expect((input as HTMLInputElement).value).toBe("");
    expect(updateSettings).not.toHaveBeenCalled();
  });
  it("设置目标消费一次打开学校AI配置并定位连接分类，普通下次不自动打开", async () => {
    requestSchoolModelSetup();
    const view = render(
      <SettingsView initialSection="archive-settings-title" />,
    );
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByRole("button", { name: "打开申请" });
    expect(
      document
        .querySelector(".settings-page")
        ?.getAttribute("data-initial-section"),
    ).toBe("configuration-title");
    expect(localStorage.getItem("sjtu.ai.connection-source")).toBeNull();
    expect(updateSettings).not.toHaveBeenCalled();
    view.unmount();
    render(<SettingsView />);
    await screen.findAllByRole("button", { name: "修改配置" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("已保存其他供应商不会被学校路线偏好覆盖", async () => {
    localStorage.setItem("sjtu.ai.connection-source", "school");
    vi.mocked(getSettings).mockResolvedValue({
      ...status,
      ai_key_saved: true,
      ai_base_url: "https://custom.example.test/v1",
    });
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    fireEvent.click(buttons[1]);
    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog)
        .getByRole("tab", { name: "自定义 API" })
        .getAttribute("aria-selected"),
    ).toBe("true");
    expect(within(dialog).getByText("Base URL")).toBeTruthy();
    expect(updateSettings).not.toHaveBeenCalled();
  });
});

describe("Canvas个人测试令牌兼容说明", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    vi.mocked(getSettings).mockResolvedValue(status);
    vi.mocked(openExternal).mockResolvedValue({ status: "opened" });
    vi.mocked(saveCredential).mockResolvedValue({
      ...status,
      canvas_token_saved: true,
    });
  });
  afterEach(cleanup);
  async function openCanvas() {
    render(<SettingsView />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "修改配置" }))[0],
    );
    return screen.getByRole("dialog", { name: "Canvas 配置" });
  }
  it("官方账户入口直接可见，在配置内打开并返回保留令牌", async () => {
    const dialog = await openCanvas();
    const input = within(dialog).getByLabelText("Canvas 令牌");
    fireEvent.change(input, { target: { value: "personal-test-fixture" } });
    const guide = within(dialog).getByRole("button", {
      name: "打开账户设置",
    });
    expect(guide.closest("details")).toBeNull();
    fireEvent.click(guide);
    const browser = await screen.findByTestId("configuration-browser");
    expect(browser.getAttribute("data-site")).toBe("canvas");
    expect(browser.getAttribute("data-url")).toBe(
      "https://oc.sjtu.edu.cn/profile/settings",
    );
    expect(browser.getAttribute("data-inline")).toBe("false");
    expect(openExternal).not.toHaveBeenCalled();
    expect(saveCredential).not.toHaveBeenCalled();
    fireEvent.click(within(browser).getByRole("button", { name: "返回配置" }));
    const restored = screen.getByRole("dialog", { name: "Canvas 配置" });
    expect(
      (within(restored).getByLabelText("Canvas 令牌") as HTMLInputElement)
        .value,
    ).toBe("personal-test-fixture");
    fireEvent.click(within(restored).getByText("令牌说明"));
    expect(within(restored).getByText(/仅支持个人令牌/)).toBeTruthy();
    expect(within(restored).getByText(/令牌仅显示一次/)).toBeTruthy();
  });
  it("官方网页返回后保存失败保留输入，重试仍走原凭据路径", async () => {
    vi.mocked(saveCredential).mockRejectedValueOnce(
      new Error("配置保存失败，请重试"),
    );
    const dialog = await openCanvas();
    fireEvent.change(within(dialog).getByLabelText("Canvas 令牌"), {
      target: { value: "personal-test-fixture" },
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "打开账户设置" }),
    );
    fireEvent.click(
      within(await screen.findByTestId("configuration-browser")).getByRole(
        "button",
        { name: "返回配置" },
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
    await screen.findByText("配置保存失败，请重试");
    expect(
      (screen.getByLabelText("Canvas 令牌") as HTMLInputElement).value,
    ).toBe("personal-test-fixture");
    fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
    await waitFor(() => expect(saveCredential).toHaveBeenCalledTimes(2));
    expect(saveCredential).toHaveBeenLastCalledWith(
      "canvas",
      "personal-test-fixture",
    );
    expect(updateSettings).not.toHaveBeenCalled();
  });
});

describe("Canvas设置目标一次消费", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    vi.mocked(getSettings).mockResolvedValue({
      ...status,
      ai_key_saved: true,
      ai_base_url: "https://custom.example.test/v1",
    });
  });
  afterEach(cleanup);
  it("Canvas请求直接打开账户配置并定位账户分类，不改变其他供应商配置", async () => {
    requestCanvasSetup();
    render(<SettingsView initialSection="archive-settings-title" />);
    const dialog = await screen.findByRole("dialog", { name: "Canvas 配置" });
    expect(within(dialog).getByLabelText("Canvas 令牌")).toBeTruthy();
    expect(
      document
        .querySelector(".settings-page")
        ?.getAttribute("data-initial-section"),
    ).toBe("configuration-title");
    expect(updateSettings).not.toHaveBeenCalled();
    expect(saveCredential).not.toHaveBeenCalled();
    expect(localStorage.getItem("sjtu.ai.connection-source")).toBeNull();
  });
  it("最新Canvas请求与学校目标互斥，关闭后普通下次不再弹窗", async () => {
    requestSchoolModelSetup();
    requestCanvasSetup();
    const view = render(<SettingsView />);
    const dialog = await screen.findByRole("dialog", { name: "Canvas 配置" });
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    view.unmount();
    render(<SettingsView />);
    const buttons = await screen.findAllByRole("button", { name: "修改配置" });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(buttons[1]);
    const ai = screen.getByRole("dialog", { name: "AI 模型 配置" });
    expect(
      within(ai)
        .getByRole("tab", { name: "自定义 API" })
        .getAttribute("aria-selected"),
    ).toBe("true");
    expect(updateSettings).not.toHaveBeenCalled();
    expect(saveCredential).not.toHaveBeenCalled();
  });
});

describe("SettingsView explicit archive entry", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    vi.mocked(getSettings).mockResolvedValue(status);
  });
  afterEach(cleanup);
  it("passes the archive category through and exposes directory selection without opening account configuration", async () => {
    render(<SettingsView initialSection="archive-settings-title" />);
    await screen.findByRole("heading", { name: "归档偏好" });
    expect(
      document
        .querySelector(".settings-page")
        ?.getAttribute("data-initial-section"),
    ).toBe("archive-settings-title");
    expect(screen.getByRole("button", { name: "选择目录" })).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(pickArchiveRoot).not.toHaveBeenCalled();
    expect(updateSettings).not.toHaveBeenCalled();
  });
});

describe("使用引导内联配置", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    vi.mocked(getSettings).mockResolvedValue(status);
    vi.mocked(saveCredential).mockResolvedValue({
      ...status,
      canvas_token_saved: true,
    });
  });
  afterEach(cleanup);

  it("复用真实Canvas表单，留在引导且没有模态层，关闭通知父流程", async () => {
    const close = vi.fn();
    const { container } = render(
      <SettingsView
        guidedConfiguration="canvas"
        onConfigurationClosed={close}
      />,
    );
    const region = await screen.findByRole("region", { name: "Canvas 配置" });
    expect(container.contains(region)).toBe(true);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelector("[data-modal-layer]")).toBeNull();
    expect(screen.queryByText("MCP 服务")).toBeNull();
    fireEvent.click(within(region).getByRole("button", { name: "返回引导" }));
    expect(close).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("region", { name: "Canvas 配置" })).toBeNull();
  });

  it("内联官方网页返回保留输入，保存失败不退出，成功才通知父流程", async () => {
    const close = vi.fn();
    vi.mocked(saveCredential).mockRejectedValueOnce(new Error("模拟保存失败"));
    render(
      <SettingsView
        guidedConfiguration="canvas"
        onConfigurationClosed={close}
      />,
    );
    const input = await screen.findByLabelText("Canvas 令牌");
    fireEvent.change(input, { target: { value: "guided-token-fixture" } });
    fireEvent.click(screen.getByRole("button", { name: "打开账户设置" }));
    const browser = await screen.findByTestId("configuration-browser");
    expect(browser.getAttribute("data-inline")).toBe("true");
    expect(screen.queryByRole("region", { name: "Canvas 配置" })).toBeNull();
    fireEvent.click(within(browser).getByRole("button", { name: "返回配置" }));
    expect(
      (screen.getByLabelText("Canvas 令牌") as HTMLInputElement).value,
    ).toBe("guided-token-fixture");
    fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
    await screen.findByText("模拟保存失败");
    expect(close).not.toHaveBeenCalled();
    expect(
      (screen.getByLabelText("Canvas 令牌") as HTMLInputElement).value,
    ).toBe("guided-token-fixture");
    fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
    await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
    expect(saveCredential).toHaveBeenLastCalledWith(
      "canvas",
      "guided-token-fixture",
    );
  });

  it("AI引导默认致远一号，申请网页内联打开，返回仍可切换自定义", async () => {
    const hash = window.location.hash;
    render(
      <SettingsView guidedConfiguration="ai" onConfigurationClosed={vi.fn()} />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "打开申请" }));
    const browser = await screen.findByTestId("configuration-browser");
    expect(browser.getAttribute("data-site")).toBe("portal");
    expect(browser.getAttribute("data-url")).toBe(
      "https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start",
    );
    expect(browser.getAttribute("data-inline")).toBe("true");
    expect(window.location.hash).toBe(hash);
    fireEvent.click(within(browser).getByRole("button", { name: "返回配置" }));
    fireEvent.mouseDown(screen.getByRole("tab", { name: "自定义 API" }), {
      button: 0,
      ctrlKey: false,
    });
    expect(await screen.findByLabelText("API Key")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("语音引导真实配置", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getSettings).mockResolvedValue(status);
  });
  afterEach(cleanup);
  it("复用真实表单，学校入口与返回不自动写配置或转写", async () => {
    const close = vi.fn();
    render(
      <SettingsView
        guidedConfiguration="speech"
        onConfigurationClosed={close}
      />,
    );
    const speech = await screen.findByRole("region", { name: "语音配置" });
    expect(within(speech).getByRole("tab", { name: "交大转录" })).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(
      within(speech).getByRole("button", { name: "使用交大转录" }),
    );
    fireEvent.click(
      within(speech).getByRole("button", { name: "登录交大转录" }),
    );
    const browser = await screen.findByTestId("configuration-browser");
    expect(browser.getAttribute("data-site")).toBe("transcribe");
    expect(browser.getAttribute("data-inline")).toBe("true");
    fireEvent.click(within(browser).getByRole("button", { name: "返回配置" }));
    expect(
      screen
        .getByRole("tab", { name: "交大转录" })
        .getAttribute("aria-selected"),
    ).toBe("true");
    fireEvent.click(within(speech).getByRole("button", { name: "返回引导" }));
    expect(close).toHaveBeenCalledOnce();
    expect(updateSettings).not.toHaveBeenCalled();
    expect(transcribeSelectedAudio).not.toHaveBeenCalled();
  });
});

describe("Canvas本机登录", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getSettings).mockResolvedValue(status);
  });
  afterEach(cleanup);
  it("复用本机登录打开课程首页，返回保留输入，不保存或读取令牌", async () => {
    vi.mocked(connectCanvasWeb).mockResolvedValue({
      status: "signed_in",
      site: "canvas",
      url: "https://oc.sjtu.edu.cn/",
    });
    render(
      <SettingsView
        guidedConfiguration="canvas"
        onConfigurationClosed={vi.fn()}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Canvas 令牌"), {
      target: { value: "existing-draft-fixture" },
    });
    fireEvent.click(screen.getByRole("button", { name: "使用本机登录" }));
    const browser = await screen.findByTestId("configuration-browser");
    expect(browser.getAttribute("data-site")).toBe("canvas");
    expect(browser.getAttribute("data-url")).toBe("https://oc.sjtu.edu.cn/");
    expect(browser.getAttribute("data-preserve-session")).toBe("true");
    await within(browser).findByText("Canvas 网页已连接。");
    fireEvent.click(within(browser).getByRole("button", { name: "返回配置" }));
    expect(screen.getByLabelText("Canvas 令牌")).toHaveProperty(
      "value",
      "existing-draft-fixture",
    );
    expect(screen.getByText("Canvas 网页已连接。")).toBeTruthy();
    expect(connectCanvasWeb).toHaveBeenCalledOnce();
    expect(saveCredential).not.toHaveBeenCalled();
    expect(updateSettings).not.toHaveBeenCalled();
  });
  it.each(["opening", "needs_login"])(
    "状态%s打开当前官方页，不假称登录成功",
    async (statusName) => {
      vi.mocked(connectCanvasWeb).mockResolvedValue({
        status: statusName,
        site: "canvas",
      } as never);
      render(<SettingsView guidedConfiguration="canvas" />);
      fireEvent.click(
        await screen.findByRole("button", { name: "使用本机登录" }),
      );
      const browser = await screen.findByTestId("configuration-browser");
      expect(browser.getAttribute("data-site")).toBe("canvas");
      expect(browser.getAttribute("data-url")).toBe("https://oc.sjtu.edu.cn/");
      fireEvent.click(
        within(browser).getByRole("button", { name: "返回配置" }),
      );
      expect(screen.queryByText("Canvas 网页已连接。")).toBeNull();
      expect(saveCredential).not.toHaveBeenCalled();
    },
  );
  it.each([
    ["missing_token", "未保存 Canvas 令牌，可手动配置。"],
    ["invalid_token", "Canvas 令牌已失效，请重新配置。"],
    ["forbidden", "Canvas 登录权限不足，可手动登录。"],
    ["network_error", "Canvas 网络未连接，请稍后重试。"],
    ["server_error", "Canvas 服务暂不可用，请稍后重试。"],
    ["credential_unavailable", "本机凭据暂不可用，可手动配置。"],
  ])("状态%s保留具体失败与手动入口", async (statusName, message) => {
    vi.mocked(connectCanvasWeb).mockResolvedValue({
      status: statusName,
      site: "canvas",
    } as never);
    render(<SettingsView guidedConfiguration="canvas" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "使用本机登录" }),
    );
    const browser = await screen.findByTestId("configuration-browser");
    await within(browser).findByText(message);
    fireEvent.click(within(browser).getByRole("button", { name: "返回配置" }));
    expect(screen.queryByTestId("configuration-browser")).toBeNull();
    expect(screen.getByRole("button", { name: "打开账户设置" })).toHaveProperty(
      "disabled",
      false,
    );
    expect(saveCredential).not.toHaveBeenCalled();
    expect(updateSettings).not.toHaveBeenCalled();
  });
  it("连接等待期间立即显示当前Canvas会话，返回后结果不重新打开", async () => {
    let finish!: (value: unknown) => void;
    vi.mocked(connectCanvasWeb).mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }) as never,
    );
    render(<SettingsView guidedConfiguration="canvas" />);
    fireEvent.change(await screen.findByLabelText("Canvas 令牌"), {
      target: { value: "pending-draft-fixture" },
    });
    fireEvent.click(screen.getByRole("button", { name: "使用本机登录" }));
    const browser = screen.getByTestId("configuration-browser");
    expect(browser.getAttribute("data-preserve-session")).toBe("true");
    expect(browser.getAttribute("data-url")).toBe("https://oc.sjtu.edu.cn/");
    expect(within(browser).getByText("正在连接 Canvas 网页…")).toBeTruthy();
    fireEvent.click(within(browser).getByRole("button", { name: "返回配置" }));
    expect(screen.getByLabelText("Canvas 令牌")).toHaveProperty(
      "value",
      "pending-draft-fixture",
    );
    finish({
      status: "signed_in",
      site: "canvas",
      url: "https://oc.sjtu.edu.cn/",
    });
    await Promise.resolve();
    expect(screen.queryByText("Canvas 网页已连接。")).toBeNull();
    expect(screen.getByText("已返回配置，可继续手动配置。")).toBeTruthy();
    expect(screen.getByRole("button", { name: "使用本机登录" })).toHaveProperty(
      "disabled",
      false,
    );
    expect(screen.queryByTestId("configuration-browser")).toBeNull();
    expect(connectCanvasWeb).toHaveBeenCalledOnce();
  });

  it("本机课程连接和手动令牌申请保持不同官方目标", async () => {
    vi.mocked(connectCanvasWeb).mockResolvedValue({
      status: "signed_in",
      site: "canvas",
      url: "https://oc.sjtu.edu.cn/",
    });
    render(<SettingsView guidedConfiguration="canvas" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "使用本机登录" }),
    );
    const courses = await screen.findByTestId("configuration-browser");
    expect(courses.getAttribute("aria-label")).toBe("2/7 · Canvas 课程");
    expect(courses.getAttribute("data-url")).toBe("https://oc.sjtu.edu.cn/");
    expect(courses.getAttribute("data-preserve-session")).toBe("true");
    await within(courses).findByText("Canvas 网页已连接。");
    fireEvent.click(within(courses).getByRole("button", { name: "返回配置" }));
    fireEvent.click(screen.getByRole("button", { name: "打开账户设置" }));
    const settings = await screen.findByTestId("configuration-browser");
    expect(settings.getAttribute("aria-label")).toBe(
      "2/7 · Canvas 官方账户设置",
    );
    expect(settings.getAttribute("data-url")).toBe(
      "https://oc.sjtu.edu.cn/profile/settings",
    );
    expect(settings.getAttribute("data-preserve-session")).toBe("false");
    expect(connectCanvasWeb).toHaveBeenCalledOnce();
    expect(saveCredential).not.toHaveBeenCalled();
  });

  it("在途禁止重复连接，关闭后的迟到结果不重新打开网页", async () => {
    let finish!: (value: unknown) => void;
    vi.mocked(connectCanvasWeb).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }) as never,
    );
    const view = render(<SettingsView guidedConfiguration="canvas" />);
    const button = await screen.findByRole("button", { name: "使用本机登录" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(connectCanvasWeb).toHaveBeenCalledOnce();
    view.unmount();
    finish({
      status: "signed_in",
      site: "canvas",
      url: "https://oc.sjtu.edu.cn/",
    });
    await Promise.resolve();
    expect(screen.queryByTestId("configuration-browser")).toBeNull();
  });
});
