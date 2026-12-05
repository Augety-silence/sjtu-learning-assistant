// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { CampusConnections } from "@/components/CampusConnections";
import { invoke } from "@/lib/api";
import { cleanup, fireEvent, render, screen } from "@/test/render";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
const connected = {
  connected: true,
  cloud_connected: true,
  mail_connected: true,
  mail_account: "demo@sjtu.edu.cn",
};

describe("校园云盘与邮箱", () => {
  it("无需单独配置密钥或邮箱密码即可连接同步", async () => {
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "campus_sso_connect"
        ? { mail_count: 2, status: connected }
        : connected,
    );
    render(<CampusConnections />);
    await screen.findByText("demo@sjtu.edu.cn");
    expect(document.querySelector('input[type="password"]')).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "连接并同步" }));
    expect(
      await screen.findByText("云盘与邮箱已连接，本轮归档 2 封邮件。"),
    ).toBeTruthy();
    expect(invoke).toHaveBeenCalledWith("campus_sso_connect");
  });
  it("没有校园登录时禁用同步", async () => {
    vi.mocked(invoke).mockResolvedValue({ connected: false });
    render(<CampusConnections />);
    await screen.findByRole("button", { name: "登录校园账户" });
    expect(
      screen
        .getByRole("button", { name: "连接并同步" })
        .hasAttribute("disabled"),
    ).toBe(true);
  });
  it("显示接入失败原因，不将错误当成已连接", async () => {
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_sso_connect") throw new Error("校园登录已过期。");
      return connected;
    });
    render(<CampusConnections />);
    await screen.findByText("demo@sjtu.edu.cn");
    fireEvent.click(screen.getByRole("button", { name: "连接并同步" }));
    expect(await screen.findByText("校园登录已过期。")).toBeTruthy();
  });
});
