// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MarketSetupDialog } from "@/components/MarketSetupDialog";
import { StartupGuide } from "@/components/StartupGuide";
import { invoke } from "@/lib/api";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
const mocked = vi.mocked(invoke);
const draft = {
  draftId: "fixture-draft",
  kind: "mcp",
  item: {
    id: "mcp/notion",
    name: "Notion",
    description: "连接个人文档。",
    connection: {
      transport: "streamable-http",
      url: "https://mcp.notion.com/mcp",
    },
    auth: { method: "oauth", credentialFields: [] },
  },
};
beforeEach(() => {
  vi.stubGlobal("pywebview", { api: { invoke: vi.fn() } });
  let pending = true;
  mocked.mockImplementation(async (action) => {
    if (action === "market_pending") {
      const request = pending ? { kind: "mcp", id: "mcp/notion" } : null;
      pending = false;
      return { request };
    }
    if (action === "market_prepare") return draft;
    if (action === "market_confirm")
      return { status: "saved", serviceId: "market-notion", oauth: true };
    if (action === "market_oauth_start")
      return {
        jobId: "fixture-job",
        serviceId: "market-notion",
        status: "waiting_login",
      };
    if (action === "market_oauth_cancel")
      return {
        jobId: "fixture-job",
        serviceId: "market-notion",
        status: "cancelled",
      };
    return {};
  });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  delete document.documentElement.dataset.productPreview;
});
describe("MarketSetupDialog", () => {
  it("shows identical setup and authorization guidance only once", async () => {
    const note = "按官方说明配置个人账户。";
    const previous = mocked.getMockImplementation()!;
    mocked.mockImplementation(async (action, payload) =>
      action === "market_prepare"
        ? {
            ...draft,
            item: {
              ...draft.item,
              setupNotes: note,
              auth: { ...draft.item.auth, notes: note },
            },
          }
        : previous(action, payload),
    );
    render(<MarketSetupDialog onOpenSettings={() => {}} />);
    await screen.findByRole("dialog", { name: "配置 Notion" });
    expect(screen.getAllByText(note)).toHaveLength(1);
  });

  it("keeps the suspended startup guide draft and restores its focus layer", async () => {
    let acceptPending!: (value: unknown) => void;
    const pending = new Promise((resolve) => {
      acceptPending = resolve;
    });
    const previous = mocked.getMockImplementation()!;
    mocked.mockImplementation(async (action, payload) =>
      action === "market_pending"
        ? ((await pending) as never)
        : previous(action, payload),
    );
    const dismiss = vi.fn(),
      stepChange = vi.fn();
    function Host() {
      const [active, setActive] = useState(false);
      return (
        <>
          <StartupGuide
            suspended={active}
            onStepChange={stepChange}
            onDismiss={dismiss}
            onComplete={() => {}}
            content={<textarea aria-label="引导配置草稿" defaultValue="" />}
          />
          <MarketSetupDialog
            onOpenSettings={() => {}}
            onActiveChange={setActive}
          />
        </>
      );
    }
    render(<Host />);
    const input = screen.getByRole("textbox", {
      name: "引导配置草稿",
    }) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "保留未保存草稿" } });
    acceptPending({ request: { kind: "mcp", id: "mcp/notion" } });
    await screen.findByRole("dialog", { name: "配置 Notion" });
    expect(screen.queryByRole("dialog", { name: "首次使用引导" })).toBeNull();
    expect(document.querySelector("textarea")).toBe(input);
    fireEvent.click(screen.getByRole("button", { name: "关闭配置窗口" }));
    await screen.findByRole("dialog", { name: "首次使用引导" });
    expect(screen.getByRole("textbox", { name: "引导配置草稿" })).toBe(input);
    expect(input.value).toBe("保留未保存草稿");
    expect(input.closest("[inert]")).toBeNull();
    expect(dismiss).not.toHaveBeenCalled();
    expect(stepChange).not.toHaveBeenCalled();
  });

  it("does not request market resources before a desktop bridge is ready", () => {
    vi.stubGlobal("pywebview", undefined);
    render(<MarketSetupDialog onOpenSettings={() => {}} />);
    expect(mocked).not.toHaveBeenCalled();
  });
  it("does not poll from the gallery with a preview bridge", () => {
    document.documentElement.dataset.productPreview = "true";
    render(<MarketSetupDialog onOpenSettings={() => {}} />);
    expect(mocked).not.toHaveBeenCalled();
  });
  it("shows catalogue preview and imports only after the confirmation click", async () => {
    render(<MarketSetupDialog onOpenSettings={() => {}} />);
    await screen.findByRole("dialog");
    expect(mocked.mock.calls.some((call) => call[0] === "market_confirm")).toBe(
      false,
    );
    fireEvent.click(screen.getByRole("button", { name: /确认并配置服务/ }));
    await screen.findByRole("button", { name: /登录第三方并连接/ });
    expect(mocked).toHaveBeenCalledWith("market_confirm", {
      draftId: "fixture-draft",
      fields: {},
      confirmed: true,
    });
  });
  it("starts the local login and cancels when the dialog closes", async () => {
    render(<MarketSetupDialog onOpenSettings={() => {}} />);
    await screen.findByRole("dialog");
    fireEvent.click(screen.getByRole("button", { name: /确认并配置服务/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /登录第三方并连接/ }),
    );
    await screen.findByRole("button", { name: /取消登录/ });
    fireEvent.click(screen.getByRole("button", { name: "关闭配置窗口" }));
    await waitFor(() =>
      expect(mocked).toHaveBeenCalledWith("market_oauth_cancel", {
        jobId: "fixture-job",
      }),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
