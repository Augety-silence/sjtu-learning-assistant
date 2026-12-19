// @vitest-environment jsdom
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CampusBrowserScreen } from "@/components/CampusBrowserScreen";
import { CampusConnections } from "@/components/CampusConnections";
import { invoke } from "@/lib/api";
import { resetBrowserPresentationForTest } from "@/lib/campusBrowserPresentation";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@/test/render";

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
  resetBrowserPresentationForTest();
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

describe("CampusBrowserScreen内嵌真实网页", () => {
  let geometry = { x: 60, y: 120, width: 720, height: 420 };
  beforeEach(() => {
    vi.resetAllMocks();
    geometry = { x: 60, y: 120, width: 720, height: 420 };
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
      () => ({
        ...geometry,
        top: geometry.y,
        left: geometry.x,
        right: geometry.x + geometry.width,
        bottom: geometry.y + geometry.height,
        toJSON() {},
      }),
    );
    vi.mocked(invoke).mockImplementation(async (operation) => {
      if (operation === "campus_web_navigate") return { site: "web" } as never;
      if (operation === "campus_web_open") return { site: "canvas" } as never;
      if (operation === "campus_sso_status")
        return { connected: false } as never;
      return {} as never;
    });
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("保留会话先确认内嵌能力，再挂载且不重复打开或导航", async () => {
    let finish!: (value: unknown) => void;
    const onSessionStatus = vi.fn();
    vi.mocked(invoke).mockImplementation((operation) =>
      operation === "campus_web_status"
        ? (new Promise((resolve) => {
            finish = resolve;
          }) as never)
        : (Promise.resolve({}) as never),
    );
    const view = render(
      <CampusBrowserScreen
        inline
        preserveSession
        site="canvas"
        url="https://oc.sjtu.edu.cn/profile/settings"
        onSessionStatus={onSessionStatus}
        onClose={vi.fn()}
      />,
    );
    expect(screen.queryByLabelText("官方校园网页")).toBeNull();
    expect(invoke).not.toHaveBeenCalledWith(
      "campus_web_mount",
      expect.anything(),
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_status", {}),
    );
    finish({
      supported: true,
      presentation: "embedded",
      canvas_connection: { status: "signed_in", site: "canvas" },
    });
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ site: "canvas", visible: true }),
      ),
    );
    expect(invoke).toHaveBeenCalledWith("campus_web_status", {});
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(
          ([name]) =>
            name === "campus_web_open" || name === "campus_web_navigate",
        ),
    ).toBe(false);
    await waitFor(() =>
      expect(onSessionStatus).toHaveBeenCalledWith({
        supported: true,
        presentation: "embedded",
        canvas_connection: { status: "signed_in", site: "canvas" },
      }),
    );
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(
          ([name]) =>
            name === "campus_web_open" || name === "campus_web_navigate",
        ),
    ).toBe(false);
    view.unmount();
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ site: "canvas", visible: false }),
      ),
    );
  });

  it("保留会话卸载后不接收迟到状态，不重新挂载", async () => {
    let finish!: (value: unknown) => void;
    const onSessionStatus = vi.fn();
    vi.mocked(invoke).mockImplementation((operation) =>
      operation === "campus_web_status"
        ? (new Promise((resolve) => {
            finish = resolve;
          }) as never)
        : (Promise.resolve({}) as never),
    );
    const view = render(
      <CampusBrowserScreen
        inline
        preserveSession
        site="canvas"
        onSessionStatus={onSessionStatus}
        onClose={vi.fn()}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_status", {}),
    );
    view.unmount();
    const visibleMounts = vi
      .mocked(invoke)
      .mock.calls.filter(
        ([name, args]) =>
          name === "campus_web_mount" &&
          (args as { visible?: boolean }).visible,
      ).length;
    finish({ canvas_connection: { status: "signed_in", site: "canvas" } });
    await Promise.resolve();
    expect(onSessionStatus).not.toHaveBeenCalled();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(
          ([name, args]) =>
            name === "campus_web_mount" &&
            (args as { visible?: boolean }).visible,
        ),
    ).toHaveLength(visibleMounts);
  });

  it("指定网址走导航，并按返回的真实平台挂载", async () => {
    render(
      <CampusBrowserScreen
        inline
        site="portal"
        url="https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start"
        onClose={vi.fn()}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_navigate", {
        site: "portal",
        profile: "default",
        action: "url",
        url: "https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start",
      }),
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({
          site: "web",
          visible: true,
          rect: geometry,
        }),
      ),
    );
    expect(
      vi.mocked(invoke).mock.calls.some(([name]) => name === "campus_web_open"),
    ).toBe(false);
  });

  it("内嵌模式保留步骤和配置插槽，不锁外部焦点或创建模态层", async () => {
    const view = render(
      <div>
        <button type="button">外部入口</button>
        <CampusBrowserScreen
          inline
          title="Canvas课程连接"
          backLabel="返回课程配置"
          headerContent={<span>第2步，共7步</span>}
          footer={<button type="button">已有令牌，连接课程</button>}
          site="canvas"
          onClose={vi.fn()}
        />
      </div>,
    );
    const region = screen.getByRole("region", { name: "Canvas课程连接" });
    expect(view.container.contains(region)).toBe(true);
    expect(region.hasAttribute("data-modal-layer")).toBe(false);
    expect(region.hasAttribute("aria-modal")).toBe(false);
    expect(within(region).getByText("第2步，共7步")).toBeTruthy();
    expect(
      within(region).getByRole("button", { name: "已有令牌，连接课程" }),
    ).toBeTruthy();
    expect(
      within(region).getByRole("button", { name: "返回课程配置" }),
    ).toBeTruthy();
    const outside = screen.getByRole("button", { name: "外部入口" });
    outside.focus();
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ visible: true }),
      ),
    );
    expect(document.activeElement).toBe(outside);
    expect(outside.closest("[inert]")).toBeNull();
  });

  it("返回时卸载并隐藏同一实际平台的原生网页", async () => {
    function Host() {
      const [open, setOpen] = useState(true);
      return open ? (
        <CampusBrowserScreen
          inline
          site="portal"
          url="https://form.sjtu.edu.cn/"
          backLabel="返回引导"
          onClose={() => setOpen(false)}
        />
      ) : (
        <span>第5步仍在</span>
      );
    }
    render(<Host />);
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ site: "web", visible: true }),
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "返回引导" }));
    expect(screen.getByText("第5步仍在")).toBeTruthy();
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ site: "web", visible: false }),
      ),
    );
  });

  it("内嵌Escape返回宿主配置并阻止外层引导关闭", async () => {
    const dismissGuide = vi.fn();
    const outerEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) dismissGuide();
    };
    document.addEventListener("keydown", outerEscape);
    function Host() {
      const [browser, setBrowser] = useState(true);
      return (
        <div>
          <span>第2步，Canvas配置仍在</span>
          {browser ? (
            <CampusBrowserScreen
              inline
              site="canvas"
              onClose={() => setBrowser(false)}
            />
          ) : (
            <button type="button">继续填写Canvas配置</button>
          )}
        </div>
      );
    }
    try {
      render(<Host />);
      await waitFor(() =>
        expect(invoke).toHaveBeenCalledWith(
          "campus_web_mount",
          expect.objectContaining({ site: "canvas", visible: true }),
        ),
      );
      fireEvent.keyDown(screen.getByRole("button", { name: "返回" }), {
        key: "Escape",
      });
      expect(dismissGuide).not.toHaveBeenCalled();
      expect(
        screen.getByRole("button", { name: "继续填写Canvas配置" }),
      ).toBeTruthy();
      expect(screen.getByText("第2步，Canvas配置仍在")).toBeTruthy();
      await waitFor(() =>
        expect(invoke).toHaveBeenCalledWith(
          "campus_web_mount",
          expect.objectContaining({ site: "canvas", visible: false }),
        ),
      );
    } finally {
      document.removeEventListener("keydown", outerEscape);
    }
  });

  it("输入法组词的Escape不退出内嵌浏览器", async () => {
    const close = vi.fn();
    render(<CampusBrowserScreen inline site="canvas" onClose={close} />);
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ visible: true }),
      ),
    );
    fireEvent.keyDown(screen.getByRole("button", { name: "返回" }), {
      key: "Escape",
      isComposing: true,
      keyCode: 229,
    });
    expect(close).not.toHaveBeenCalled();
  });

  it("卸载后迟到的导航结果不会显示网页", async () => {
    let finish!: (result: unknown) => void;
    vi.mocked(invoke).mockImplementation((operation) =>
      operation === "campus_web_navigate"
        ? (new Promise((resolve) => {
            finish = resolve;
          }) as never)
        : (Promise.resolve({}) as never),
    );
    const view = render(
      <CampusBrowserScreen
        inline
        site="canvas"
        url="https://oc.sjtu.edu.cn/profile/settings"
        onClose={vi.fn()}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_navigate",
        expect.objectContaining({ site: "canvas" }),
      ),
    );
    view.unmount();
    finish({ site: "canvas" });
    await Promise.resolve();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(
          ([name, args]) =>
            name === "campus_web_mount" &&
            (args as { visible?: boolean }).visible,
        ),
    ).toBe(false);
  });

  it("未指定网址沿用平台打开，resize更新网页矩形", async () => {
    render(<CampusBrowserScreen inline site="canvas" onClose={vi.fn()} />);
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "canvas",
        profile: "default",
      }),
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ site: "canvas", rect: geometry }),
      ),
    );
    geometry = { x: 20, y: 80, width: 540, height: 350 };
    fireEvent(window, new Event("resize"));
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ site: "canvas", rect: geometry }),
      ),
    );
  });

  it("普通模式继续portal并拥有最高模态层", async () => {
    const view = render(
      <CampusBrowserScreen title="官方登录" site="canvas" onClose={vi.fn()} />,
    );
    const dialog = screen.getByRole("dialog", { name: "官方登录" });
    expect(view.container.contains(dialog)).toBe(false);
    expect(dialog.hasAttribute("data-modal-layer")).toBe(true);
    expect(dialog.getAttribute("aria-modal")).toBe("true");
  });

  it("旧登录模式保留登录与连接检查，不改走普通网页导航", async () => {
    render(
      <CampusBrowserScreen
        login
        site="mail"
        url="https://oc.sjtu.edu.cn/"
        onClose={vi.fn()}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_sso_login", {}),
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_sso_status"),
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({
          site: "mail",
          fit_content: true,
          visible: true,
        }),
      ),
    );
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(
          ([name]) =>
            name === "campus_web_navigate" || name === "campus_web_open",
        ),
    ).toBe(false);
  });
});

describe("引导网页布局", () => {
  it("适配原生网页宽度，指引和网页为独立区域", async () => {
    const view = render(
      <CampusBrowserScreen
        inline
        fitContent
        site="canvas"
        url="https://oc.sjtu.edu.cn/profile/settings#access_tokens_holder"
        headerContent={<p>复制令牌后返回配置</p>}
        onClose={vi.fn()}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ fit_content: true }),
      ),
    );
    const help = screen.getByRole("complementary", { name: "当前操作指引" });
    const viewport = view.container.querySelector(".campus-login-viewport");
    expect(help.parentElement).toBe(viewport?.parentElement);
    expect(viewport?.contains(help)).toBe(false);
    expect(within(help).getByText("复制令牌后返回配置")).toBeTruthy();
  });
});

describe("校园网页能力与失败恢复", () => {
  it("Windows内嵌普通SSO保留真实登录检查，不以打开成功完成引导", async () => {
    const complete = vi.fn();
    let signedIn = false;
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_sso_login")
        return {
          supported: true,
          presentation: "embedded",
          site: "mail",
        } as never;
      if (action === "campus_sso_status")
        return { ...connected, connected: signedIn } as never;
      return {} as never;
    });
    render(
      <CampusBrowserScreen
        login
        connectServices={false}
        onComplete={complete}
        onClose={vi.fn()}
      />,
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ visible: true, detached: false }),
      ),
    );
    expect(screen.getByLabelText("官方校园网页")).toBeTruthy();
    expect(complete).not.toHaveBeenCalled();
    signedIn = true;
    fireEvent.click(screen.getByRole("button", { name: "检查登录状态" }));
    await waitFor(() => expect(complete).toHaveBeenCalledOnce());
    expect(invoke).not.toHaveBeenCalledWith("campus_sso_connect");
  });

  it("不支持时没有空网页区域，也不接受模拟已登录状态", async () => {
    const complete = vi.fn();
    const close = vi.fn();
    const unavailable = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "campus_sso_login"
        ? ({ supported: false, presentation: "unavailable" } as never)
        : (connected as never),
    );
    render(
      <CampusBrowserScreen
        login
        onComplete={complete}
        onUnavailable={unavailable}
        onClose={close}
      />,
    );
    await screen.findByText("官方网页暂未打开");
    expect(screen.queryByLabelText("官方校园网页")).toBeNull();
    expect(invoke).not.toHaveBeenCalledWith(
      "campus_web_mount",
      expect.anything(),
    );
    expect(invoke).not.toHaveBeenCalledWith("campus_sso_status");
    expect(complete).not.toHaveBeenCalled();
    expect(unavailable).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole("button", { name: "返回" }));
    expect(close).toHaveBeenCalledOnce();
  });

  it.each(["detached", "external"])(
    "%s普通登录可重新打开和检查但不挂载",
    async (presentation) => {
      let opens = 0;
      vi.mocked(invoke).mockImplementation(async (action) => {
        if (action === "campus_sso_login") {
          opens++;
          return { supported: true, presentation } as never;
        }
        if (action === "campus_web_present")
          return { supported: true, presentation } as never;
        return { connected: false } as never;
      });
      render(<CampusBrowserScreen login onClose={vi.fn()} />);
      await screen.findByText(
        presentation === "external"
          ? "官方页面已在系统浏览器打开"
          : "官方页面已在独立窗口打开",
      );
      expect(screen.queryByLabelText("官方校园网页")).toBeNull();
      expect(invoke).not.toHaveBeenCalledWith(
        "campus_web_mount",
        expect.anything(),
      );
      fireEvent.click(screen.getByRole("button", { name: "检查登录状态" }));
      await waitFor(() =>
        expect(invoke).toHaveBeenCalledWith("campus_sso_status"),
      );
      fireEvent.click(
        screen.getByRole("button", {
          name: presentation === "detached" ? "显示独立窗口" : "重新打开登录页",
        }),
      );
      if (presentation === "detached") {
        await waitFor(() =>
          expect(invoke).toHaveBeenCalledWith("campus_web_present", {
            site: "mail",
            profile: "default",
            mode: "window",
          }),
        );
        expect(opens).toBe(1);
      } else await waitFor(() => expect(opens).toBe(2));
      expect(invoke).not.toHaveBeenCalledWith(
        "campus_web_mount",
        expect.anything(),
      );
    },
  );

  it("挂载失败移除空区域并允许返回，清理仍发送隐藏租约", async () => {
    const close = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action, args) => {
      if (action === "campus_web_open")
        return { supported: true, presentation: "embedded" } as never;
      if (action === "campus_web_mount" && args?.visible)
        throw new Error("Windows校园网页控件无法连接");
      return {} as never;
    });
    render(<CampusBrowserScreen onClose={close} />);
    await screen.findByText("Windows校园网页控件无法连接");
    expect(screen.queryByLabelText("官方校园网页")).toBeNull();
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({ visible: false, lease_ms: 4000 }),
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "返回" }));
    expect(close).toHaveBeenCalledOnce();
  });

  it.each([{}, { supported: false, presentation: "unavailable" }])(
    "保留会话能力未知或不可用，不按signed_in误判可挂载",
    async (capability) => {
      const onSessionStatus = vi.fn();
      vi.mocked(invoke).mockResolvedValue({
        ...capability,
        canvas_connection: { status: "signed_in", site: "canvas" },
      } as never);
      render(
        <CampusBrowserScreen
          preserveSession
          site="canvas"
          onSessionStatus={onSessionStatus}
          onClose={vi.fn()}
        />,
      );
      await waitFor(() =>
        expect(invoke).toHaveBeenCalledWith("campus_web_status", {}),
      );
      expect(screen.queryByLabelText("官方校园网页")).toBeNull();
      expect(invoke).not.toHaveBeenCalledWith(
        "campus_web_mount",
        expect.anything(),
      );
      expect(onSessionStatus).not.toHaveBeenCalled();
    },
  );
});

it("未知显式展示模式不当成内嵌能力", async () => {
  vi.mocked(invoke).mockResolvedValue({
    supported: true,
    presentation: "future-mode",
  } as never);
  render(<CampusBrowserScreen onClose={vi.fn()} />);
  await screen.findByText("官方网页暂未打开");
  expect(screen.queryByLabelText("官方校园网页")).toBeNull();
  expect(invoke).not.toHaveBeenCalledWith(
    "campus_web_mount",
    expect.anything(),
  );
});

describe("校园网页窄矮窗口操作指引", () => {
  const setViewport = (width: number, height: number) => {
    vi.stubGlobal("innerWidth", width);
    vi.stubGlobal("innerHeight", height);
    fireEvent(window, new Event("resize"));
  };
  const showGuide = () =>
    render(
      <CampusBrowserScreen
        inline
        site="canvas"
        headerContent={<p>在官方页面完成账户设置。</p>}
        onClose={vi.fn()}
      />,
    );
  const disclosure = () =>
    screen.getByText("操作指引").parentElement as HTMLDetailsElement;

  beforeEach(() => {
    vi.mocked(invoke).mockResolvedValue({
      supported: true,
      presentation: "embedded",
      states: [],
    } as never);
  });

  it.each([
    [800, 600],
    [760, 512],
    [640, 480],
  ])("%d×%d默认收起，展开后仍可手动检查连接", async (width, height) => {
    setViewport(width, height);
    showGuide();
    await screen.findByLabelText("官方校园网页");
    expect(disclosure().open).toBe(false);
    const browser = screen.getByRole("region", { name: "校内网页" });
    expect(
      within(browser.querySelector("header") as HTMLElement).queryByRole(
        "button",
        { name: "检查连接状态" },
      ),
    ).toBeNull();
    fireEvent.click(screen.getByText("操作指引"));
    expect(disclosure().open).toBe(true);
    const checks = vi
      .mocked(invoke)
      .mock.calls.filter(([action]) => action === "campus_web_status").length;
    fireEvent.click(screen.getByRole("button", { name: "检查连接状态" }));
    await waitFor(() =>
      expect(
        vi
          .mocked(invoke)
          .mock.calls.filter(([action]) => action === "campus_web_status")
          .length,
      ).toBeGreaterThan(checks),
    );
  });

  it("960×640默认展开，未手动选择时随窗口尺寸收起和恢复", () => {
    setViewport(960, 640);
    showGuide();
    expect(disclosure().open).toBe(true);
    setViewport(760, 512);
    expect(disclosure().open).toBe(false);
    setViewport(960, 640);
    expect(disclosure().open).toBe(true);
  });

  it.each(["Enter", " "])("%s展开后resize保留用户选择，仍可收起", (key) => {
    setViewport(640, 480);
    showGuide();
    const summary = screen.getByText("操作指引");
    summary.focus();
    fireEvent.keyDown(summary, { key });
    expect(disclosure().open).toBe(true);
    setViewport(960, 640);
    setViewport(640, 480);
    expect(disclosure().open).toBe(true);
    fireEvent.keyDown(summary, { key });
    expect(disclosure().open).toBe(false);
    setViewport(960, 640);
    expect(disclosure().open).toBe(false);
  });

  it.each(["detached", "external"])(
    "%s仍在主操作区提供手动检查，收起指引不隐藏恢复操作",
    async (presentation) => {
      setViewport(640, 480);
      vi.mocked(invoke).mockResolvedValue({
        supported: true,
        presentation,
        states: [],
      } as never);
      showGuide();
      await screen.findByText(
        presentation === "external"
          ? "官方页面已在系统浏览器打开"
          : "官方页面已在独立窗口打开",
      );
      const browser = screen.getByRole("region", { name: "校内网页" });
      expect(
        within(browser.querySelector("header") as HTMLElement).getByRole(
          "button",
          { name: "检查连接状态" },
        ),
      ).toBeTruthy();
    },
  );

  it("收起指引后返回与Escape仍可关闭内嵌网页", async () => {
    setViewport(640, 480);
    const close = vi.fn();
    render(
      <CampusBrowserScreen
        inline
        headerContent={<p>在官方页面完成账户设置。</p>}
        onClose={close}
      />,
    );
    await screen.findByLabelText("官方校园网页");
    fireEvent.click(screen.getByRole("button", { name: "返回" }));
    expect(close).toHaveBeenCalledOnce();
    fireEvent.keyDown(screen.getByRole("region", { name: "校内网页" }), {
      key: "Escape",
    });
    expect(close).toHaveBeenCalledTimes(2);
  });
});
