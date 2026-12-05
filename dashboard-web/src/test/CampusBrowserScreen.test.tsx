// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CampusBrowserScreen } from "@/components/CampusBrowserScreen";
import { CampusConnections } from "@/components/CampusConnections";
import { invoke } from "@/lib/api";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
const connected = {
  state: "connected",
  connected: true,
  mail_connected: true,
  cloud_connected: true,
  mail_account: "demo@sjtu.edu.cn",
  login_revision: 1,
};
beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.mocked(invoke).mockImplementation(async (action) =>
    action === "campus_sso_connect" ? { status: connected } : connected,
  );
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

describe("应用内全屏校园登录", () => {
  it("系统浏览器使用HTTPS回调时恢复手动完成入口", async () => {
    const callback = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "jaccount_authorize"
        ? { presentation: "external", automatic_callback: false }
        : { authorized: false, state: "authorizing" },
    );
    render(
      <CampusBrowserScreen
        login
        oauth
        onClose={vi.fn()}
        onExternalCallback={callback}
      />,
    );
    await waitFor(() => expect(callback).toHaveBeenCalledOnce());
  });
  it("官方 OAuth 授权完成后同步，不使用邮箱云盘 Cookie 连接判断", async () => {
    const done = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "jaccount_authorize") return { presentation: "embedded" };
      if (action === "jaccount_sync") return { status: { authorized: true } };
      return { authorized: true, state: "connected" };
    });
    render(
      <CampusBrowserScreen login oauth onClose={vi.fn()} onAuthorized={done} />,
    );
    await waitFor(() => expect(done).toHaveBeenCalledOnce());
    expect(invoke).toHaveBeenCalledWith("jaccount_authorize", {});
    expect(invoke).toHaveBeenCalledWith("jaccount_sync");
    expect(invoke).not.toHaveBeenCalledWith("campus_sso_connect");
  });
  it("重新授权期间旧令牌不提前关闭官方登录页面", async () => {
    const done = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "jaccount_authorize"
        ? { presentation: "embedded" }
        : { authorized: true, state: "authorizing" },
    );
    render(
      <CampusBrowserScreen login oauth onClose={vi.fn()} onAuthorized={done} />,
    );
    await screen.findByText(
      "请在官方页面授权。完成后自动同步课表、考试与成绩。",
    );
    expect(done).not.toHaveBeenCalled();
    expect(invoke).not.toHaveBeenCalledWith("jaccount_sync");
  });
  it("系统浏览器授权回退不挂载不支持的原生视图", async () => {
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "jaccount_authorize"
        ? { presentation: "external" }
        : { authorized: false, state: "authorizing" },
    );
    render(<CampusBrowserScreen login oauth onClose={vi.fn()} />);
    await screen.findByText("请在系统浏览器完成官方授权，应用会自动检查结果。");
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(([name]) => name === "campus_web_mount"),
    ).toBe(false);
  });
  it("首次打开失败后能重试官方登录入口，无需退出配置", async () => {
    let attempts = 0;
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_sso_login" && ++attempts === 1)
        throw new Error("清除尚未完成。");
      return { ...connected, connected: false };
    });
    render(<CampusConnections />);
    fireEvent.click(
      await screen.findByRole("button", { name: "登录校园账户" }),
    );
    await screen.findByText("清除尚未完成。");
    fireEvent.click(screen.getByRole("button", { name: "重新打开登录页" }));
    await screen.findByText("请在官方页面登录。完成后自动连接邮箱与云盘。");
    expect(attempts).toBe(2);
    expect(screen.getByRole("dialog", { name: "校园账户登录" })).toBeTruthy();
  });
  it("直接打开全屏官方页，连接完成后自动返回，不触发AI侧栏", async () => {
    const complete = vi.fn();
    const aiBrowser = vi.fn();
    window.addEventListener("sjtu-open-ai-browser", aiBrowser);
    render(<CampusConnections onComplete={complete} />);
    fireEvent.click(await screen.findByRole("button", { name: "重新登录" }));
    await waitFor(() => expect(complete).toHaveBeenCalledOnce());
    expect(invoke).toHaveBeenCalledWith("campus_sso_login", {});
    expect(invoke).toHaveBeenCalledWith("campus_sso_connect");
    expect(screen.queryByRole("dialog", { name: "校园账户登录" })).toBeNull();
    expect(aiBrowser).not.toHaveBeenCalled();
    window.removeEventListener("sjtu-open-ai-browser", aiBrowser);
  });
  it("连接失败时保留登录页面，不返回主页面或误报配置完成", async () => {
    const complete = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_sso_connect")
        throw new Error("邮箱登录尚未完成。");
      return connected;
    });
    render(<CampusConnections onComplete={complete} />);
    fireEvent.click(await screen.findByRole("button", { name: "重新登录" }));
    await screen.findByText("邮箱登录尚未完成。");
    expect(screen.getByRole("dialog", { name: "校园账户登录" })).toBeTruthy();
    expect(complete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "返回" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({
        visible: false,
        site: "mail",
        fit_content: true,
      }),
    );
  });
  it("等待校园身份认证时不自动执行连接", async () => {
    let firstStatus = true;
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_sso_status") {
        if (firstStatus) {
          firstStatus = false;
          return connected;
        }
        return { ...connected, connected: false };
      }
      return {};
    });
    render(<CampusConnections />);
    fireEvent.click(await screen.findByRole("button", { name: "重新登录" }));
    await screen.findByText("请在官方页面登录。完成后自动连接邮箱与云盘。");
    expect(invoke).not.toHaveBeenCalledWith("campus_sso_connect");
  });
});
