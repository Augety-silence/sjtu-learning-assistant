// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { JAccountConnections } from "@/components/JAccountConnections";
import { invoke } from "@/lib/api";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
const status = {
  state: "callback_required",
  configured: true,
  authorized: false,
  client_id: "test-client",
  redirect_uri: "",
  requested_scopes: ["basic", "lessons"],
  client_validated: false,
  capabilities: {},
  last_ablation: null,
  profile: {},
};
beforeEach(() => {
  vi.mocked(invoke).mockResolvedValue(status);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("统一交大连接", () => {
  it("设置只显示入口，凭据仅在弹窗中填写；没有注册地址不能登录", async () => {
    render(<JAccountConnections />);
    expect(screen.queryByLabelText("jAccount Client Secret")).toBeNull();
    expect(invoke).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "管理连接" }));
    await screen.findByText(
      "已保存密钥。还需补充申请中注册的回调地址才能登录。",
    );
    expect(
      screen.getByRole("button", { name: "统一登录" }).hasAttribute("disabled"),
    ).toBe(true);
    expect(
      (screen.getByLabelText("jAccount Client Secret") as HTMLInputElement)
        .value,
    ).toBe("");
  });
  it("保存后清空密钥，不把授权码和密钥写入浏览器存储", async () => {
    render(<JAccountConnections />);
    fireEvent.click(screen.getByRole("button", { name: "管理连接" }));
    await screen.findByText(
      "已保存密钥。还需补充申请中注册的回调地址才能登录。",
    );
    fireEvent.change(screen.getByLabelText("jAccount Client Secret"), {
      target: { value: "test-secret" },
    });
    fireEvent.change(screen.getByLabelText("jAccount 注册回调地址"), {
      target: { value: "https://example.org/callback" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
    await screen.findByText("已保存到本机配置。");
    expect(invoke).toHaveBeenCalledWith("jaccount_configure", {
      client_id: "test-client",
      client_secret: "test-secret",
      redirect_uri: "https://example.org/callback",
      scopes: "basic lessons",
    });
    expect(
      (screen.getByLabelText("jAccount Client Secret") as HTMLInputElement)
        .value,
    ).toBe("");
    expect(JSON.stringify(localStorage)).not.toContain("test-secret");
  });
  it("内容缺失时展示保留连接；失败后可重试和关闭窗口", async () => {
    vi.mocked(invoke).mockResolvedValue({
      ...status,
      authorized: true,
      state: "connected",
      capabilities: { mail: { state: "metadata_only", count: 2 } },
      last_ablation: {
        comparisons: {
          mail: { decision: "retain", baseline_count: 2, oauth_count: 2 },
        },
      },
    });
    render(<JAccountConnections />);
    fireEvent.click(screen.getByRole("button", { name: "管理连接" }));
    await screen.findByText("邮件列表已接入；正文与附件沿用现有邮箱连接。");
    expect(screen.getByText("保留现有连接")).toBeTruthy();
    vi.mocked(invoke).mockRejectedValueOnce(
      new Error("交大服务未开放此权限。"),
    );
    fireEvent.click(screen.getByRole("button", { name: "同步内容" }));
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "交大服务未开放此权限。",
    );
    await waitFor(() =>
      expect(
        screen
          .getByRole("button", { name: "同步内容" })
          .hasAttribute("disabled"),
      ).toBe(false),
    );
    fireEvent.click(screen.getByRole("button", { name: "关闭配置窗口" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
