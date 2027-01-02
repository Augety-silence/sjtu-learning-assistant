// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AIBrowserPanel } from "@/components/AIBrowserPanel";
import { CampusFacilitiesView } from "@/components/CampusFacilitiesView";
import { CampusWebView } from "@/components/CampusWebView";
import { JAccountConnections } from "@/components/JAccountConnections";
import { resetBrowserPresentationForTest } from "@/lib/campusBrowserPresentation";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  resetBrowserPresentationForTest();
  invoke.mockReset();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

afterEach(() => {
  cleanup();
  resetBrowserPresentationForTest();
  vi.clearAllMocks();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("浏览器打开防图书馆座位抢占与授权联动", () => {
  it("历史存储残留 library_seat 时，普通打开浏览器自动回落到默认平台而非图书馆座位", async () => {
    localStorage.setItem("sjtu.ai.browser-site", "library_seat");
    invoke.mockResolvedValue({
      supported: true,
      access_mode: "full",
      sites: [
        { id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn/" },
        { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
        {
          id: "library_seat",
          label: "图书馆座位",
          url: "https://libseat.sjtu.edu.cn/",
        },
      ],
      states: [
        {
          profile: "default",
          site: "drive",
          phase: "loaded",
          host: "pan.sjtu.edu.cn",
          auth: "signed_in",
        },
      ],
    });
    render(<AIBrowserPanel onClose={() => {}} busy={false} />);
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "drive",
        profile: "default",
      }),
    );
    expect(invoke).not.toHaveBeenCalledWith(
      "campus_web_open",
      expect.objectContaining({ site: "library_seat" }),
    );
  });

  it("显式请求打开 library_seat 时仍可打开，但不会污染下次默认打开站点", async () => {
    localStorage.setItem("sjtu.ai.browser-site", "canvas");
    invoke.mockResolvedValue({
      supported: true,
      access_mode: "full",
      sites: [
        { id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn/" },
        {
          id: "library_seat",
          label: "图书馆座位",
          url: "https://libseat.sjtu.edu.cn/",
        },
      ],
      states: [
        {
          profile: "default",
          site: "library_seat",
          phase: "loaded",
          host: "libseat.sjtu.edu.cn",
          auth: "needs_login",
        },
      ],
    });
    render(
      <AIBrowserPanel
        websiteRequest={{ site: "library_seat", profile: "default" }}
        onClose={() => {}}
        busy={false}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "library_seat",
        profile: "default",
      }),
    );
    expect(localStorage.getItem("sjtu.ai.browser-site")).toBe("canvas");
    expect(await screen.findByText("需登录")).toBeTruthy();
  });

  it("打开阶段状态竞态返回旧 foreground=library_seat 时不会抢占正在打开的平台", async () => {
    invoke.mockImplementation(async (name: string) => {
      if (name === "campus_web_open") {
        return { supported: true, site: "drive", profile: "default" };
      }
      return {
        supported: true,
        access_mode: "full",
        sites: [
          { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
          {
            id: "library_seat",
            label: "图书馆座位",
            url: "https://libseat.sjtu.edu.cn/",
          },
        ],
        foreground: { default: "library_seat" },
        states: [
          {
            profile: "default",
            site: "library_seat",
            phase: "loaded",
            host: "libseat.sjtu.edu.cn",
            auth: "signed_in",
          },
        ],
        contexts: [
          {
            profile: "default",
            site: "library_seat",
            phase: "loaded",
            host: "libseat.sjtu.edu.cn",
            auth: "signed_in",
            background_only: true,
          },
        ],
      };
    });
    render(<AIBrowserPanel onClose={() => {}} busy={false} />);
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "drive",
        profile: "default",
      }),
    );
    expect(
      screen.getByRole("button", { name: "选择校内平台" }).textContent,
    ).toContain("交大云盘");
    fireEvent.click(screen.getByRole("button", { name: "浏览器选项" }));
    expect(
      screen.queryByRole("button", { name: "切换到图书馆座位" }),
    ).toBeNull();
  });

  it("独立窗口被隐藏关闭时（visibility=hidden）准确提示独立窗口已关闭", async () => {
    invoke.mockResolvedValue({
      supported: true,
      access_mode: "full",
      sites: [
        { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
      ],
      states: [
        {
          profile: "default",
          site: "drive",
          phase: "loaded",
          host: "pan.sjtu.edu.cn",
          surface_mode: "window",
          placement: "hidden",
          visibility: "hidden",
          auth: "signed_in",
        },
      ],
      contexts: [
        {
          profile: "default",
          site: "drive",
          phase: "loaded",
          host: "pan.sjtu.edu.cn",
          surface_mode: "window",
          placement: "hidden",
          visibility: "hidden",
          auth: "signed_in",
        },
      ],
    });
    render(<AIBrowserPanel onClose={() => {}} busy={false} />);
    expect(await screen.findByText("独立窗口已关闭")).toBeTruthy();
    expect(screen.getByRole("button", { name: "重新打开窗口" })).toBeTruthy();
  });

  it("全屏登录页出现时侧栏浏览器立即隐藏原生视图避免遮挡", async () => {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
      x: 600,
      y: 100,
      width: 500,
      height: 600,
      top: 100,
      left: 600,
      bottom: 700,
      right: 1100,
      toJSON: () => ({}),
    });
    invoke.mockResolvedValue({
      supported: true,
      access_mode: "full",
      sites: [
        { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
      ],
      states: [
        {
          profile: "default",
          site: "drive",
          phase: "loaded",
          host: "pan.sjtu.edu.cn",
          surface_mode: "embedded",
          auth: "signed_in",
        },
      ],
    });
    render(<AIBrowserPanel onClose={() => {}} busy={false} />);
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ site: "drive", visible: true }),
      ),
    );
    const blocker = document.createElement("div");
    blocker.className = "campus-login-viewport";
    blocker.dataset.campusSite = "mail";
    blocker.dataset.campusProfile = "default";
    await act(async () => {
      document.body.appendChild(blocker);
    });
    await waitFor(() =>
      expect(invoke).toHaveBeenLastCalledWith(
        "campus_web_mount",
        expect.objectContaining({ site: "drive", visible: false }),
      ),
    );
    blocker.remove();
  });

  it("在选项菜单切换校内平台后自动关闭菜单释放网页视口", async () => {
    invoke.mockResolvedValue({
      supported: true,
      access_mode: "full",
      sites: [
        { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
        { id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn/" },
      ],
      states: [
        {
          profile: "default",
          site: "drive",
          phase: "loaded",
          host: "pan.sjtu.edu.cn",
          auth: "signed_in",
        },
      ],
    });
    render(<AIBrowserPanel onClose={() => {}} busy={false} />);
    fireEvent.click(screen.getByRole("button", { name: "浏览器选项" }));
    expect(screen.getByRole("dialog", { name: "浏览器选项" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("校内平台"), {
      target: { value: "canvas" },
    });
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "浏览器选项" })).toBeNull(),
    );
  });

  it("图书馆与会议室面板处于非活跃状态时不发起后台空位轮询", () => {
    render(<CampusFacilitiesView active={false} />);
    expect(invoke).not.toHaveBeenCalledWith(
      "campus_facilities_query",
      expect.anything(),
    );
  });

  it("统一交大登录卡片在校园 SSO 连接后同步显示已连接状态", async () => {
    invoke.mockImplementation(async (action: string) => {
      if (action === "campus_sso_status") {
        return {
          state: "connected",
          connected: true,
          mail_connected: true,
          cloud_connected: true,
          mail_account: "student@sjtu.edu.cn",
        };
      }
      return {
        state: "not_configured",
        configured: false,
        authorized: false,
        client_id: "",
        redirect_uri: "",
        requested_scopes: [],
        client_validated: false,
        capabilities: {},
        last_ablation: null,
        profile: {},
      };
    });
    render(<JAccountConnections />);
    expect(invoke).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "管理连接" }));
    await screen.findByText("student@sjtu.edu.cn");
    fireEvent.click(screen.getByRole("button", { name: "关闭配置窗口" }));
    await waitFor(() => expect(screen.getByText("已连接")).toBeTruthy());
  });

  it("启动阶段短暂挂载失败在后续成功挂载或页面加载完成后自动清除，不残留红色报错条", async () => {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
      x: 600,
      y: 100,
      width: 500,
      height: 600,
      top: 100,
      left: 600,
      bottom: 700,
      right: 1100,
      toJSON: () => ({}),
    });
    let mountAttempts = 0;
    invoke.mockImplementation(async (action: string) => {
      if (action === "campus_web_mount") {
        mountAttempts += 1;
        if (mountAttempts === 1) {
          throw new Error(
            "应用内校园网页已关闭或加载失败，请重新打开官方页面。",
          );
        }
        return { status: "mounted" };
      }
      if (action === "campus_web_open") {
        return { supported: true, site: "drive", profile: "default" };
      }
      return {
        supported: true,
        access_mode: "full",
        sites: [
          { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
        ],
        states: [
          {
            profile: "default",
            site: "drive",
            phase: mountAttempts >= 2 ? "loaded" : "opening",
            host: "pan.sjtu.edu.cn",
            surface_mode: "embedded",
            auth: "signed_in",
          },
        ],
      };
    });
    render(<AIBrowserPanel onClose={() => {}} busy={false} />);
    await waitFor(() =>
      expect(
        screen.getByText(
          "应用内校园网页已关闭或加载失败，请重新打开官方页面。",
        ),
      ).toBeTruthy(),
    );
    await act(async () => {
      window.dispatchEvent(new Event("resize"));
    });
    await waitFor(() =>
      expect(
        screen.queryByText(
          "应用内校园网页已关闭或加载失败，请重新打开官方页面。",
        ),
      ).toBeNull(),
    );
  });

  it("曾通过设施入口临时打开图书馆座位，关闭侧栏后再次点浏览器自动回到常用平台", async () => {
    localStorage.setItem("sjtu.ai.browser-site", "canvas");
    invoke.mockResolvedValue({
      supported: true,
      access_mode: "full",
      sites: [
        { id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn/" },
        {
          id: "library_seat",
          label: "图书馆座位",
          url: "https://libseat.sjtu.edu.cn/",
        },
      ],
      states: [
        {
          profile: "default",
          site: "library_seat",
          phase: "loaded",
          host: "libseat.sjtu.edu.cn",
          auth: "signed_in",
        },
      ],
    });
    const req = { site: "library_seat" as const, profile: "default" as const };
    const view = render(
      <AIBrowserPanel
        websiteRequest={req}
        active={true}
        panelOpen={true}
        onClose={() => {}}
        busy={false}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "library_seat",
        profile: "default",
      }),
    );
    // Close the side panel
    view.rerender(
      <AIBrowserPanel
        websiteRequest={req}
        active={false}
        panelOpen={false}
        onClose={() => {}}
        busy={false}
      />,
    );
    invoke.mockClear();
    // Reopen side panel via the Browser button (no new websiteRequest)
    view.rerender(
      <AIBrowserPanel
        websiteRequest={req}
        active={true}
        panelOpen={true}
        onClose={() => {}}
        busy={false}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "canvas",
        profile: "default",
      }),
    );
    expect(
      screen.getByRole("button", { name: "选择校内平台" }).textContent,
    ).toContain("Canvas");
  });

  it("关闭侧栏期间统一登录把 foreground 切到邮箱，重开侧栏保持原平台不被抢占", async () => {
    localStorage.setItem("sjtu.ai.browser-site", "canvas");
    let foregroundSite = "canvas";
    invoke.mockImplementation(async (name: string) => {
      if (name === "campus_web_activate") {
        foregroundSite = "canvas";
        return { supported: true, site: "canvas", profile: "default" };
      }
      return {
        supported: true,
        access_mode: "full",
        sites: [
          { id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn/" },
          { id: "mail", label: "交大邮箱", url: "https://mail.sjtu.edu.cn/" },
        ],
        foreground: { default: foregroundSite },
        states: [
          {
            profile: "default",
            site: foregroundSite,
            phase: "loaded",
            host:
              foregroundSite === "canvas"
                ? "oc.sjtu.edu.cn"
                : "mail.sjtu.edu.cn",
            auth: "signed_in",
          },
        ],
        contexts: [
          {
            profile: "default",
            site: "canvas",
            phase: "loaded",
            host: "oc.sjtu.edu.cn",
            auth: "signed_in",
          },
          {
            profile: "default",
            site: "mail",
            phase: "loaded",
            host: "mail.sjtu.edu.cn",
            auth: "signed_in",
          },
        ],
      };
    });
    const view = render(
      <AIBrowserPanel
        active={true}
        panelOpen={true}
        onClose={() => {}}
        busy={false}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "canvas",
        profile: "default",
      }),
    );
    view.rerender(
      <AIBrowserPanel
        active={false}
        panelOpen={false}
        onClose={() => {}}
        busy={false}
      />,
    );
    foregroundSite = "mail";
    invoke.mockClear();
    view.rerender(
      <AIBrowserPanel
        active={true}
        panelOpen={true}
        onClose={() => {}}
        busy={false}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_activate", {
        site: "canvas",
        profile: "default",
      }),
    );
    expect(
      screen.getByRole("button", { name: "选择校内平台" }).textContent,
    ).toContain("Canvas");
  });

  it("清除网页登录态进入 cleared 阶段后，重新打开侧栏会重新触发 campus_web_open", async () => {
    localStorage.setItem("sjtu.ai.browser-site", "drive");
    let phase = "loaded";
    invoke.mockImplementation(async (name: string) => {
      if (name === "campus_web_open") {
        phase = "opening";
        return { supported: true, site: "drive", profile: "default" };
      }
      return {
        supported: true,
        access_mode: "full",
        sites: [
          { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
        ],
        states: [
          {
            profile: "default",
            site: "drive",
            phase,
            host: "pan.sjtu.edu.cn",
            auth: "signed_in",
          },
        ],
        contexts: [
          {
            profile: "default",
            site: "drive",
            phase,
            host: "pan.sjtu.edu.cn",
            auth: "signed_in",
          },
        ],
      };
    });
    const view = render(
      <AIBrowserPanel
        active={true}
        panelOpen={true}
        onClose={() => {}}
        busy={false}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "drive",
        profile: "default",
      }),
    );
    phase = "cleared";
    view.rerender(
      <AIBrowserPanel
        active={false}
        panelOpen={false}
        onClose={() => {}}
        busy={false}
      />,
    );
    invoke.mockClear();
    view.rerender(
      <AIBrowserPanel
        active={true}
        panelOpen={true}
        onClose={() => {}}
        busy={false}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "drive",
        profile: "default",
      }),
    );
  });

  it("校内网页卡片隐藏 example.com 通用占位入口，并保留常用平台与设施入口", async () => {
    invoke.mockResolvedValue({
      supported: true,
      profiles: [{ id: "default", label: "默认账户" }],
      sites: [
        { id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn/" },
        { id: "web", label: "网页", url: "https://example.com/" },
      ],
      states: [],
      platform_scope: "macOS 14及以上",
    });
    render(<CampusWebView />);
    await screen.findByText("Canvas");
    expect(screen.queryByText("example.com")).toBeNull();
  });
});
