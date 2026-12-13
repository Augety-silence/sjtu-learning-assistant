// @vitest-environment jsdom

import { MotionConfig } from "motion/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import {
  createAiChatSession,
  getSettings,
  invoke,
  sendAiChatMessage,
  updateSettings,
} from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";
import {
  act,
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
  }: {
    guidedConfiguration?: string;
    onConfigurationClosed?: () => void;
  }) => (
    <section aria-label="设置页面" data-configuration={guidedConfiguration}>
      <h1>设置</h1>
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

const markerKey = "sjtu.startup-guide.v1";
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
function nextTo(step: number) {
  for (let current = 1; current < step; current += 1) {
    fireEvent.click(screen.getByRole("button", { name: "下一步" }));
  }
}

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  window.location.hash = "#/overview";
  savedSettings = settings();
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

describe("App 首次使用引导", () => {
  it("明确两个凭据均未保存且无标记时自动打开真实7步引导", async () => {
    renderApp();
    const guide = await screen.findByRole("dialog", { name: "首次使用引导" });
    expect(within(guide).getByText("1 / 7")).toBeTruthy();
    expect(within(guide).getByText("本地课程概览")).toBeTruthy();
    expect(marker()).toEqual({ status: "active", step: 1 });
    expect(updateSettings).not.toHaveBeenCalled();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(([action]) => action === "sync_trigger"),
    ).toBe(false);
  });

  it.each(["unknown", "failed"])(
    "配置状态为%s时不自动认定首次用户，仍可手动查看",
    async (state) => {
      if (state === "unknown")
        vi.mocked(getSettings).mockResolvedValue({
          theme_mode: "system",
        } as SettingsStatus);
      else vi.mocked(getSettings).mockRejectedValue(new Error("配置读取失败"));
      renderApp();
      await screen.findByRole("button", { name: "使用引导" });
      await act(async () => {
        await Promise.resolve();
      });
      expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
      await openManual();
      nextTo(6);
      expect(
        (screen.getByRole("button", { name: "试用 AI" }) as HTMLButtonElement)
          .disabled,
      ).toBe(true);
    },
  );

  it("凭据存储读取失败且两个保存标志为false时不自动认定首次用户", async () => {
    savedSettings = settings({ credential_status_error: "凭据状态读取失败" });
    renderApp();
    await act(async () => {
      await Promise.resolve();
    });
    expect(getSettings).toHaveBeenCalled();
    expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
    await openManual();
    nextTo(6);
    expect(
      (screen.getByRole("button", { name: "试用 AI" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    expect(updateSettings).not.toHaveBeenCalled();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it.each(["canvas", "ai"])("已有%s凭据时不重复认定首次用户", async (kind) => {
    savedSettings = settings(
      kind === "canvas" ? { canvas_token_saved: true } : { ai_key_saved: true },
    );
    renderApp();
    await screen.findByRole("button", { name: "使用引导" });
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
    expect(localStorage.getItem(markerKey)).toBeNull();
  });

  it("稍后配置跨App重开不再自动弹出，并从原步骤手动续接", async () => {
    const first = renderApp();
    await screen.findByRole("dialog", { name: "首次使用引导" });
    nextTo(4);
    fireEvent.click(screen.getByRole("button", { name: "稍后配置" }));
    expect(marker()).toEqual({ status: "later", step: 4 });
    first.unmount();
    renderApp();
    await screen.findByRole("button", { name: "继续使用引导" });
    expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
    await openManual();
    expect(screen.getByText("4 / 7")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "连接学校 AI" })).toBeTruthy();
  });

  it("完成后跨App重开保持完成标记，仅手动打开引导", async () => {
    const first = renderApp();
    await screen.findByRole("dialog", { name: "首次使用引导" });
    nextTo(7);
    fireEvent.click(screen.getByRole("button", { name: "开始使用" }));
    expect(marker()).toEqual({ status: "completed", step: 7 });
    first.unmount();
    renderApp();
    await screen.findByRole("button", { name: "使用引导" });
    expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
    await openManual();
    expect(screen.getByRole("dialog", { name: "首次使用引导" })).toBeTruthy();
    expect(updateSettings).not.toHaveBeenCalled();
  });

  it.each([2, 4, 5])(
    "第%s步在向导内打开配置，关闭直接回原步骤且不改路由",
    async (step) => {
      seedMarker("active", step);
      renderApp();
      const guide = await screen.findByRole("dialog", { name: "首次使用引导" });
      expect(
        within(guide).getByRole("region", { name: "设置页面" }),
      ).toBeTruthy();
      expect(window.location.hash).toBe("#/overview");
      const returnButton = within(guide).getByRole("button", {
        name: "返回引导",
      });
      returnButton.focus();
      fireEvent.click(returnButton);
      await waitFor(() =>
        expect(document.activeElement).toBe(
          within(guide).getByRole("heading", {
            name:
              step === 2
                ? "连接 Canvas 课程"
                : step === 4
                  ? "连接学校 AI"
                  : "配置语音输入",
          }),
        ),
      );
      expect(screen.getByText(`${step} / 7`)).toBeTruthy();
      expect(screen.getByRole("dialog", { name: "首次使用引导" })).toBeTruthy();
      expect(marker()).toEqual({ status: "active", step });
      fireEvent.click(
        screen.getByRole("button", {
          name:
            step === 2
              ? "连接 Canvas"
              : step === 4
                ? "连接学校 AI"
                : "配置语音",
        }),
      );
      expect(
        within(guide).getByRole("region", { name: "设置页面" }),
      ).toBeTruthy();
      expect(updateSettings).not.toHaveBeenCalled();
      expect(sendAiChatMessage).not.toHaveBeenCalled();
    },
  );

  it("试用进入真实AI页并只预填问题，清除旧自动发送标记", async () => {
    savedSettings = settings({ ai_key_saved: true });
    seedMarker("later", 6);
    localStorage.setItem("ai-chat-auto-submit", "true");
    renderApp();
    await openManual();
    fireEvent.click(screen.getByRole("button", { name: "试用 AI" }));
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    await waitFor(() =>
      expect((input as HTMLTextAreaElement).value).toBe(
        "帮我规划本周的复习安排",
      ),
    );
    expect(localStorage.getItem("ai-chat-auto-submit")).toBeNull();
    expect(createAiChatSession).not.toHaveBeenCalled();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(updateSettings).not.toHaveBeenCalled();
  });

  it("真实AI已有问题和附件时，试用返回后保留原草稿且不自动发送", async () => {
    savedSettings = settings({ ai_key_saved: true });
    seedMarker("later", 6);
    window.location.hash = "#/ai-chat";
    renderApp();
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "我已有的复习问题" } });
    fireEvent.click(screen.getByRole("button", { name: "唤起技能与工具" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "添加本地文件" }));
    await screen.findByText("复习提纲.txt");
    fireEvent.click(screen.getByRole("button", { name: "返回工作台" }));
    await screen.findByRole("button", { name: "继续使用引导" });
    localStorage.setItem("ai-chat-auto-submit", "true");
    await openManual();
    fireEvent.click(screen.getByRole("button", { name: "试用 AI" }));
    const restored = await screen.findByRole("textbox", { name: "输入问题" });
    await waitFor(() =>
      expect((restored as HTMLTextAreaElement).value).toContain(
        "我已有的复习问题",
      ),
    );
    expect(screen.getByText("复习提纲.txt")).toBeTruthy();
    expect(createAiChatSession).not.toHaveBeenCalled();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(localStorage.getItem("ai-chat-auto-submit")).toBeNull();
  });

  it("引导停在试用时完整配置通知直接更新状态，不额外读取", async () => {
    seedMarker("later", 6);
    renderApp();
    await openManual();
    expect(
      (
        screen.getByRole("button", {
          name: "试用 AI",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    const before = vi.mocked(getSettings).mock.calls.length;
    fireEvent(
      window,
      new CustomEvent("sjtu-settings-changed", {
        detail: settings({ ai_key_saved: true }),
      }),
    );
    expect(
      (
        screen.getByRole("button", {
          name: "试用 AI",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
    expect(screen.getByText("6 / 7")).toBeTruthy();
    expect(getSettings).toHaveBeenCalledTimes(before);
    expect(createAiChatSession).not.toHaveBeenCalled();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("部分配置通知重新读取真实保存状态，再更新试用入口", async () => {
    savedSettings = settings({ ai_key_saved: true });
    seedMarker("later", 6);
    renderApp();
    await openManual();
    expect(
      (
        screen.getByRole("button", {
          name: "试用 AI",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
    const before = vi.mocked(getSettings).mock.calls.length;
    savedSettings = settings({ ai_key_saved: false });
    fireEvent(
      window,
      new CustomEvent("sjtu-settings-changed", {
        detail: { ai_key_saved: false },
      }),
    );
    await waitFor(() => expect(getSettings).toHaveBeenCalledTimes(before + 1));
    await waitFor(() =>
      expect(
        (
          screen.getByRole("button", {
            name: "试用 AI",
          }) as HTMLButtonElement
        ).disabled,
      ).toBe(true),
    );
    expect(screen.getByText("6 / 7")).toBeTruthy();
    expect(createAiChatSession).not.toHaveBeenCalled();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it.each(["resolve", "reject"])(
    "最新配置通知后旧初读迟到%s，不再自动弹出或误报缺凭据",
    async (outcome) => {
      let resolveSettings!: (value: SettingsStatus) => void;
      let rejectSettings!: (reason: Error) => void;
      vi.mocked(getSettings).mockImplementationOnce(
        () =>
          new Promise((resolve, reject) => {
            resolveSettings = resolve;
            rejectSettings = reject;
          }),
      );
      renderApp();
      await screen.findByRole("button", { name: "使用引导" });
      await act(async () => {
        window.dispatchEvent(
          new CustomEvent("sjtu-settings-changed", {
            detail: settings({ canvas_token_saved: true, ai_key_saved: true }),
          }),
        );
        if (outcome === "resolve") resolveSettings(settings());
        else rejectSettings(new Error("迟到的读取失败"));
      });
      expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
      await openManual();
      nextTo(6);
      expect(
        (screen.getByRole("button", { name: "试用 AI" }) as HTMLButtonElement)
          .disabled,
      ).toBe(false);
      expect(getSettings).toHaveBeenCalledTimes(1);
      expect(sendAiChatMessage).not.toHaveBeenCalled();
    },
  );
});
