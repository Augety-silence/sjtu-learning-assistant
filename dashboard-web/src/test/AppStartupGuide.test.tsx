// @vitest-environment jsdom

import { MotionConfig } from "motion/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import {
  authorizeUnifiedKeychain,
  getSettings,
  invoke,
  sendAiChatMessage,
  updateSettings,
} from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@/test/render";

vi.mock("@/components/OverviewView", () => ({
  OverviewView: () => <h1>本地课程概览</h1>,
}));
vi.mock("@/components/SettingsView", () => ({
  SettingsView: ({
    guidedConfiguration,
    onConfigurationClosed,
    onConfigured,
  }: {
    guidedConfiguration?: string;
    onConfigurationClosed?: () => void;
    onConfigured?: (target: "canvas" | "ai") => void;
  }) => (
    <section aria-label="设置页面" data-configuration={guidedConfiguration}>
      <h1>设置</h1>
      <button
        type="button"
        onClick={() => onConfigured?.(guidedConfiguration as "canvas" | "ai")}
      >
        保存配置
      </button>
      {guidedConfiguration && (
        <button type="button" onClick={onConfigurationClosed}>
          返回引导
        </button>
      )}
    </section>
  ),
}));
vi.mock("@/components/CourseMaterialsView", () => ({
  CourseMaterialsView: () => <h1>本地课程资料</h1>,
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  getSettings: vi.fn(),
  authorizeUnifiedKeychain: vi.fn(),
  invoke: vi.fn(),
  updateSettings: vi.fn(),
  getAiPresets: vi.fn(async () => ({
    default_preset_id: "general",
    items: [
      {
        id: "general",
        name: "学习 Agent",
        description: "学习规划",
        allowed_tools: [],
        is_default: true,
      },
    ],
  })),
  getAiChatSessions: vi.fn(async () => ({ items: [] })),
  getAiWorkspaceStatus: vi.fn(async () => ({
    configured: false,
    available: false,
    name: null,
    path: null,
    reason: null,
  })),
  getAiChatSession: vi.fn(),
  createAiChatSession: vi.fn(async () => ({
    id: "session-1",
    title: "新对话",
    model: "auto",
    thinking_depth: "standard",
    preset_id: "general",
    messages: [],
    traces: [],
  })),
  sendAiChatMessage: vi.fn(),
  pickAiAttachment: vi.fn(async () => ({
    cancelled: false,
    attachment: {
      id: 7,
      name: "复习提纲.txt",
      size: 128,
      sha256: "a".repeat(64),
      status: "local",
      cloud_ready: false,
      summary: "期末复习重点",
      tags: ["txt"],
      text_status: "ready",
    },
  })),
}));

const markerKey = "sjtu.startup-guide.v2";
function settings(overrides: Partial<SettingsStatus> = {}): SettingsStatus {
  return {
    archive_root_ready: true,
    archive_root: "/tmp/learning",
    auto_download_current_term: false,
    organize_by_category: true,
    mail_account: "",
    canvas_token_saved: false,
    mail_password_saved: false,
    cloud_token_saved: false,
    credential_storage_name: "test",
    credential_status_error: null,
    ai_enabled: false,
    ai_base_url: "",
    ai_model: "deepseek-chat",
    ai_key_saved: false,
    course_markdown_enabled: false,
    course_markdown_daily_calls: 0,
    ai_chat_send_shortcut: "enter",
    ai_reply_language: "auto",
    ai_attachment_context_budget: "balanced",
    ai_auto_open_activity: true,
    ai_code_line_numbers: false,
    theme_mode: "system",
    ...overrides,
  };
}
let savedSettings = settings();

function renderApp() {
  return render(
    <MotionConfig isStatic>
      <App />
    </MotionConfig>,
  );
}
function seedMarker(status: "active" | "later" | "completed", step: number) {
  localStorage.setItem(markerKey, JSON.stringify({ status, step }));
}
function marker() {
  return JSON.parse(localStorage.getItem(markerKey) ?? "null");
}
async function openManual() {
  fireEvent.click(
    await screen.findByRole("button", { name: /^(继续)?使用引导$/ }),
  );
  return screen.findByRole("dialog", { name: "首次使用引导" });
}
function connectionStatus(verified: string[] = []) {
  return {
    checks: Object.fromEntries(
      ["browser", "canvas", "ai"].map((target) => [
        target,
        {
          verified: verified.includes(target),
          status: "pending",
          message: verified.includes(target)
            ? `${target}已验证`
            : `${target}待验证`,
        },
      ]),
    ),
    all_required_verified: verified.length === 3,
  };
}
let verification = connectionStatus();
async function checkLogin() {
  fireEvent.click(
    await screen.findByRole("button", { name: "检查登录与网络" }),
  );
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  window.location.hash = "#/overview";
  savedSettings = settings();
  verification = connectionStatus();
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
      media: "",
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
  vi.mocked(getSettings).mockImplementation(async () => savedSettings);
  vi.mocked(invoke).mockImplementation(async (action) => {
    if (action === "onboarding_status") return verification as never;
    if (action === "onboarding_verify") return verification as never;
    if (action === "capabilities")
      return {
        courses: { items: [] },
        media: {},
        update: { check_only: true, automatic_install: false },
        mcp: { transport: "stdio", read_only: true },
      } as never;
    if (action === "sync_status")
      return {
        status: "idle",
        last_success_at: null,
        last_run_status: null,
        last_run_at: null,
      } as never;
    throw new Error(`Unexpected action: ${action}`);
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
  window.location.hash = "";
});

describe("App 实际配置引导", () => {
  it("市场预览挂起并恢复原引导，保持已保存进度且不自动导入", async () => {
    seedMarker("active", 3);
    vi.stubGlobal("pywebview", {
      api: {
        invoke: vi.fn(async () => ({
          ok: false,
          error: { code: "not_allowed" },
        })),
      },
    });
    let acceptPending!: (value: unknown) => void;
    const pending = new Promise((resolve) => {
      acceptPending = resolve;
    });
    const previous = vi.mocked(invoke).getMockImplementation()!;
    vi.mocked(invoke).mockImplementation(async (action, payload) => {
      if (action === "market_pending") return (await pending) as never;
      if (action === "market_prepare")
        return {
          draftId: "app-market-draft",
          kind: "mcp",
          item: {
            id: "mcp/notion",
            name: "Notion",
            description: "测试个人文档连接",
            auth: { method: "oauth", credentialFields: [] },
            connection: {
              transport: "streamable-http",
              url: "https://mcp.notion.com/mcp",
            },
          },
        } as never;
      return previous(action, payload);
    });
    renderApp();
    const guide = await screen.findByRole("dialog", { name: "首次使用引导" });
    expect(marker()).toEqual({ status: "active", step: 3 });
    acceptPending({ request: { kind: "mcp", id: "mcp/notion" } });
    await screen.findByRole("dialog", { name: "配置 Notion" });
    expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
    expect(document.querySelector(".startup-guide-dialog")).toBe(guide);
    expect(marker()).toEqual({ status: "active", step: 3 });
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(([action]) => action === "market_confirm"),
    ).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "关闭配置窗口" }));
    const restored = await screen.findByRole("dialog", {
      name: "首次使用引导",
    });
    expect(restored).toBe(guide);
    expect(within(restored).getByText("3 / 4")).toBeTruthy();
    expect(marker()).toEqual({ status: "active", step: 3 });
    expect(restored.closest("[inert]")).toBeNull();
  });

  it("空白配置自动进入第一步，不自动发模型请求或同步", async () => {
    renderApp();
    const guide = await screen.findByRole("dialog", { name: "首次使用引导" });
    expect(within(guide).getByText("1 / 4")).toBeTruthy();
    expect(
      await within(guide).findByRole("region", { name: "校园登录配置" }),
    ).toBeTruthy();
    expect(marker()).toEqual({ status: "active", step: 1 });
    expect(updateSettings).not.toHaveBeenCalled();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(
          ([action]) =>
            action === "onboarding_verify" || action === "sync_trigger",
        ),
    ).toBe(false);
  });
  it("保存的凭据不能代替真实验证", async () => {
    seedMarker("active", 1);
    savedSettings = settings({ canvas_token_saved: true, ai_key_saved: true });
    renderApp();
    await screen.findByRole("dialog", { name: "首次使用引导" });
    await waitFor(() => expect(screen.getByText("browser待验证")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "下一步" }));
    expect(screen.getByText("1 / 4")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
  });
  it("配置读取失败仍提供新手操作与明确重试", async () => {
    vi.mocked(getSettings).mockRejectedValue(new Error("配置读取失败"));
    renderApp();
    await screen.findByRole("dialog", { name: "首次使用引导" });
    expect(screen.getByText("配置读取失败")).toBeTruthy();
    expect(screen.getByRole("button", { name: "重新读取配置" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "打开校园登录" })).toBeTruthy();
    expect(authorizeUnifiedKeychain).not.toHaveBeenCalled();
    vi.mocked(authorizeUnifiedKeychain).mockResolvedValue(savedSettings);
    vi.mocked(getSettings).mockResolvedValue(savedSettings);
    fireEvent.click(screen.getByRole("button", { name: "重新读取配置" }));
    await waitFor(() =>
      expect(authorizeUnifiedKeychain).toHaveBeenCalledOnce(),
    );
    await waitFor(() => expect(screen.queryByText("配置读取失败")).toBeNull());
  });
  it("登录验证完成后等待用户下一步，配置始终在引导内", async () => {
    renderApp();
    await screen.findByRole("dialog", { name: "首次使用引导" });
    verification = connectionStatus(["browser"]);
    await checkLogin();
    expect(screen.getByText("1 / 4")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "下一步" }));
    const config = screen.getByRole("region", { name: "设置页面" });
    expect(config.getAttribute("data-configuration")).toBe("canvas");
    expect(window.location.hash).toBe("#/overview");
    fireEvent.click(within(config).getByRole("button", { name: "返回引导" }));
    expect(screen.getByText("2 / 4")).toBeTruthy();
    expect(screen.getByRole("region", { name: "设置页面" })).toBeTruthy();
  });
  it.each([
    [2, "canvas"],
    [3, "ai"],
  ] as const)(
    "第%s步真实保存后验证%s，保留配置与步骤",
    async (step, target) => {
      seedMarker("active", step);
      verification = connectionStatus(
        target === "canvas" ? ["browser"] : ["browser", "canvas"],
      );
      renderApp();
      await screen.findByRole("region", { name: "设置页面" });
      verification = connectionStatus(
        target === "canvas"
          ? ["browser", "canvas"]
          : ["browser", "canvas", "ai"],
      );
      fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
      await waitFor(() =>
        expect(vi.mocked(invoke)).toHaveBeenCalledWith("onboarding_verify", {
          target,
        }),
      );
      await waitFor(() =>
        expect(
          (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
            .disabled,
        ).toBe(false),
      );
      expect(screen.getByRole("region", { name: "设置页面" })).toBeTruthy();
      expect(screen.getByText(`${step} / 4`)).toBeTruthy();
      expect(window.location.hash).toBe("#/overview");
    },
  );
  it("暂存退出跨重启保留原步骤，手动返回不跳过验证", async () => {
    seedMarker("active", 3);
    const first = renderApp();
    await screen.findByRole("dialog", { name: "首次使用引导" });
    fireEvent.click(screen.getByRole("button", { name: "暂存并退出" }));
    expect(marker()).toEqual({ status: "later", step: 3 });
    first.unmount();
    renderApp();
    await screen.findByRole("button", { name: "继续使用引导" });
    expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
    await openManual();
    expect(screen.getByText("3 / 4")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
  });
  it("缺任一验证不能完成；三项有效才记录完成", async () => {
    seedMarker("active", 4);
    verification = connectionStatus(["browser", "canvas"]);
    renderApp();
    await screen.findByRole("dialog", { name: "首次使用引导" });
    expect(
      (screen.getByRole("button", { name: "完成配置" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    verification = connectionStatus(["browser", "canvas", "ai"]);
    fireEvent.click(
      screen.getByRole("button", { name: "重新检查配置 AI API" }),
    );
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "完成配置" }) as HTMLButtonElement)
          .disabled,
      ).toBe(false),
    );
    fireEvent.click(screen.getByRole("button", { name: "完成配置" }));
    expect(marker()).toEqual({ status: "completed", step: 4 });
    expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
  });
  it("旧七步完成标记迁移后重新检查，不能直接视为连接成功", async () => {
    localStorage.setItem(
      "sjtu.startup-guide.v1",
      JSON.stringify({ status: "completed", step: 7 }),
    );
    renderApp();
    await screen.findByRole("dialog", { name: "首次使用引导" });
    expect(screen.getByText("1 / 4")).toBeTruthy();
    expect(marker()).toEqual({ status: "active", step: 1 });
  });
});
