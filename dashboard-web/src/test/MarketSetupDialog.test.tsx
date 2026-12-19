// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MarketSetupDialog } from "@/components/MarketSetupDialog";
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
