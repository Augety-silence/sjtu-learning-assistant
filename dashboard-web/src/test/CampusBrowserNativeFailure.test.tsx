// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CampusBrowserScreen } from "@/components/CampusBrowserScreen";
import { invoke } from "@/lib/api";
import { act, cleanup, fireEvent, render, screen } from "@/test/render";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers();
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
  vi.clearAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const disconnected = { connected: false, login_revision: 1 };
const settle = () =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(1);
  });

describe("Windows 原生失败回执", () => {
  it.each([false, true])(
    "oauth=%s 同一批回执中网页不可用先于连接成功，不触发完成",
    async (oauth) => {
      let holdStatus = false;
      let finishStatus!: (value: unknown) => void;
      let finishConnection!: (value: unknown) => void;
      const connected = {
        connected: true,
        login_revision: 7,
        mail_connected: true,
        cloud_connected: true,
      };
      const action = oauth ? "jaccount_sync" : "campus_sso_connect";
      vi.mocked(invoke).mockImplementation(async (name) => {
        if (name === action)
          return await new Promise((resolve) => {
            finishConnection = resolve;
          });
        if (name === "campus_web_status" && holdStatus)
          return await new Promise((resolve) => {
            finishStatus = resolve;
          });
        if (name === "campus_web_status")
          return {
            supported: true,
            presentation: "embedded",
            states: [{ profile: "default", phase: "loaded" }],
          };
        if (name === "campus_sso_status") return connected;
        if (name === "jaccount_status")
          return { authorized: true, state: "connected" };
        return { supported: true, presentation: "embedded" };
      });
      const completed = vi.fn();
      const authorized = vi.fn();
      const unavailable = vi.fn();
      render(
        <CampusBrowserScreen
          login
          oauth={oauth}
          onClose={vi.fn()}
          onComplete={completed}
          onAuthorized={authorized}
          onUnavailable={unavailable}
        />,
      );
      await settle();
      expect(invoke).toHaveBeenCalledWith(action);
      holdStatus = true;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1500);
      });
      await act(async () => {
        finishStatus({ supported: false, presentation: "unavailable" });
        finishConnection({ status: { ...connected, authorized: true } });
      });
      expect(unavailable).toHaveBeenCalledOnce();
      expect(oauth ? authorized : completed).not.toHaveBeenCalled();
      expect(
        screen
          .getByRole("button", { name: "重新打开登录页" })
          .hasAttribute("disabled"),
      ).toBe(false);
    },
  );

  it.each(
    [false, true].flatMap((oauth) =>
      ["phase", "mount", "status", "unavailable"].map((channel) => ({
        oauth,
        channel,
      })),
    ),
  )(
    "oauth=$oauth 在途连接遇到 $channel 失败后可重试，旧回执不解除新连接锁",
    async ({ oauth, channel }) => {
      let phase = "loaded";
      let failure = false;
      const finishes: ((value: unknown) => void)[] = [];
      const connected = {
        connected: true,
        login_revision: 7,
        mail_connected: true,
        cloud_connected: true,
      };
      const action = oauth ? "jaccount_sync" : "campus_sso_connect";
      vi.mocked(invoke).mockImplementation(async (name) => {
        if (
          failure &&
          ((channel === "mount" && name === "campus_web_mount") ||
            (channel === "status" && name === "campus_web_status"))
        )
          throw new Error("合成网页回执失败");
        if (name === action)
          return await new Promise((resolve) => {
            finishes.push(resolve);
          });
        if (name === "campus_web_status")
          return {
            supported: !(failure && channel === "unavailable"),
            presentation:
              failure && channel === "unavailable" ? "unavailable" : "embedded",
            states: [{ profile: "default", phase }],
          };
        if (name === "campus_sso_status") return connected;
        if (name === "jaccount_status")
          return { authorized: true, state: "connected" };
        return { supported: true, presentation: "embedded" };
      });
      const unavailable = vi.fn();
      const completed = vi.fn();
      const authorized = vi.fn();
      render(
        <CampusBrowserScreen
          login
          oauth={oauth}
          onClose={vi.fn()}
          onUnavailable={unavailable}
          onComplete={completed}
          onAuthorized={authorized}
        />,
      );
      await settle();
      expect(finishes).toHaveLength(1);
      failure = true;
      if (channel === "phase") phase = "failed";
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1500);
      });
      expect(unavailable).toHaveBeenCalledOnce();
      const reopen = screen.getByRole("button", { name: "重新打开登录页" });
      expect(reopen.hasAttribute("disabled")).toBe(false);
      phase = "loaded";
      failure = false;
      fireEvent.click(reopen);
      await settle();
      expect(finishes).toHaveLength(2);
      const check = screen.getByRole("button", { name: "检查登录状态" });
      expect(check.hasAttribute("disabled")).toBe(true);
      await act(async () => {
        finishes[0]({ status: { ...connected, authorized: true } });
      });
      expect(check.hasAttribute("disabled")).toBe(true);
      expect(completed).not.toHaveBeenCalled();
      expect(authorized).not.toHaveBeenCalled();
      await act(async () => {
        finishes[1]({ status: { ...connected, authorized: true } });
      });
      expect(check.hasAttribute("disabled")).toBe(false);
      expect(oauth ? authorized : completed).toHaveBeenCalledOnce();
    },
  );

  it.each([true, false])(
    "login=%s 的异步 failed 停止挂载和轮询，显式重试才再打开",
    async (login) => {
      let attempts = 0;
      const unavailable = vi.fn();
      const done = vi.fn();
      vi.mocked(invoke).mockImplementation(async (action) => {
        if (action === "campus_sso_login" || action === "campus_web_open") {
          attempts += 1;
          return { presentation: "embedded" };
        }
        if (action === "campus_web_status")
          return {
            supported: true,
            states: [
              {
                profile: "default",
                phase: attempts === 1 ? "failed" : "loaded",
              },
            ],
          };
        if (action === "campus_sso_status") return disconnected;
        return { supported: true, presentation: "embedded" };
      });
      render(
        <CampusBrowserScreen
          login={login}
          onClose={vi.fn()}
          onUnavailable={unavailable}
          onComplete={done}
        />,
      );
      await settle();
      expect(
        screen.getByText("应用内校园网页启动或加载失败，请重新打开官方页面。"),
      ).toBeTruthy();
      expect(unavailable).toHaveBeenCalledOnce();
      expect(done).not.toHaveBeenCalled();
      const visibleMounts = () =>
        vi
          .mocked(invoke)
          .mock.calls.filter(
            ([action, payload]) =>
              action === "campus_web_mount" && payload?.visible,
          ).length;
      const before = visibleMounts();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5000);
      });
      expect(visibleMounts()).toBe(before);
      expect(attempts).toBe(1);
      fireEvent.click(
        screen.getByRole("button", {
          name: login ? "重新打开登录页" : "重新打开官方网页",
        }),
      );
      await settle();
      expect(attempts).toBe(2);
      expect(visibleMounts()).toBeGreaterThan(before);
      expect(invoke).toHaveBeenCalledWith(
        "campus_web_mount",
        expect.objectContaining({
          profile: "default",
          site: "mail",
          visible: true,
          fit_content: login,
          viewport: expect.objectContaining({
            width: expect.any(Number),
            height: expect.any(Number),
          }),
        }),
      );
      expect(done).not.toHaveBeenCalled();
      expect(
        vi
          .mocked(invoke)
          .mock.calls.some(
            ([action]) =>
              action === "campus_web_clear" ||
              action === "campus_sso_disconnect",
          ),
      ).toBe(false);
    },
  );

  it("宿主仍 opening 时旧 connected 不完成登录，loaded 后才检查并完成", async () => {
    let phase = "opening";
    const done = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_web_status")
        return { supported: true, states: [{ profile: "default", phase }] };
      if (action === "campus_sso_status")
        return { connected: true, login_revision: 1 };
      return { presentation: "embedded" };
    });
    render(
      <CampusBrowserScreen
        login
        connectServices={false}
        onClose={vi.fn()}
        onComplete={done}
      />,
    );
    await settle();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(done).not.toHaveBeenCalled();
    expect(invoke).not.toHaveBeenCalledWith("campus_sso_status");
    phase = "loaded";
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(done).toHaveBeenCalledOnce();
    expect(invoke).not.toHaveBeenCalledWith("campus_sso_connect");
  });

  it("备用账户 failed 不影响默认账户登录", async () => {
    const unavailable = vi.fn();
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_web_status")
        return {
          supported: true,
          states: [
            { profile: "default", phase: "loaded" },
            { profile: "secondary", phase: "failed" },
          ],
        };
      if (action === "campus_sso_status") return disconnected;
      return { presentation: "embedded" };
    });
    render(
      <CampusBrowserScreen
        login
        onClose={vi.fn()}
        onUnavailable={unavailable}
      />,
    );
    await settle();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(unavailable).not.toHaveBeenCalled();
    expect(
      screen.queryByText("应用内校园网页启动或加载失败，请重新打开官方页面。"),
    ).toBeNull();
  });
});
