// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BrowserLauncher } from "@/components/BrowserLauncher";
import { ExternalNavigationGuard } from "@/components/ExternalNavigationGuard";
import { InAppBrowserModal } from "@/components/InAppBrowserModal";
import { openExternal, openExternalAssignment } from "@/lib/api";
import {
  browserWindowRequested,
  resetBrowserPresentationForTest,
} from "@/lib/campusBrowserPresentation";
import { runWithSystemBrowser } from "@/lib/inAppBrowser";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

type LiveTab = {
  profile: string;
  site: string;
  context: string;
  phase: string;
  host: string;
  url: string;
  display_url: string;
  title?: string;
  placement: string;
  surface_mode: "window" | "embedded" | "hidden";
  visibility: "visible" | "hidden";
  navigation: { can_go_back: boolean; can_go_forward: boolean };
};

type PendingTab = {
  id: string;
  url: string;
  source_site: string;
  profile: string;
};

describe("InAppBrowserModal", () => {
  let supported = true;
  let liveTabs: LiveTab[] = [];
  let pendingTabs: PendingTab[] = [];
  let bridgeCalls: Array<{ action: string; payload: Record<string, unknown> }> =
    [];
  let bridge: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    resetBrowserPresentationForTest();
    supported = true;
    liveTabs = [];
    pendingTabs = [];
    bridgeCalls = [];

    class MockResizeObserver {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    vi.stubGlobal("ResizeObserver", MockResizeObserver);

    bridge = vi.fn(
      async (action: string, payload: Record<string, unknown> = {}) => {
        bridgeCalls.push({ action, payload });
        if (action === "campus_web_status") {
          return {
            ok: true,
            data: {
              supported,
              presentation: supported ? "embedded" : "unavailable",
              profiles: [{ id: "default", label: "默认账户" }],
              sites: [],
              states: [],
              contexts: [],
              browser_tabs: liveTabs.map((item) => ({ ...item })),
              pending_tabs: pendingTabs.map((item) => ({ ...item })),
            },
          };
        }
        if (action === "campus_web_navigate") {
          const site = String(payload.site);
          const navAction = String(payload.action);
          if (navAction === "url") {
            const url = String(payload.url);
            const host = new URL(url).hostname;
            const existing = liveTabs.find((item) => item.site === site);
            const next: LiveTab = {
              profile: "default",
              site,
              context: site,
              phase: "loaded",
              host,
              url,
              display_url: url,
              title: `页面 · ${host}`,
              placement: "embedded",
              surface_mode: "embedded",
              visibility: "visible",
              navigation: {
                can_go_back: Boolean(existing),
                can_go_forward: false,
              },
            };
            liveTabs = existing
              ? liveTabs.map((item) => (item.site === site ? next : item))
              : [...liveTabs, next];
          }
          return {
            ok: true,
            data: {
              status: "dispatched",
              site,
              context: site,
              action: navAction,
            },
          };
        }
        if (action === "campus_web_mount") {
          return {
            ok: true,
            data: { status: payload.visible ? "mounted" : "hidden" },
          };
        }
        if (action === "campus_web_activate") {
          return { ok: true, data: { status: "active", site: payload.site } };
        }
        if (action === "campus_web_present") {
          const site = String(payload.site);
          const mode = String(payload.mode) as "window" | "embedded" | "hidden";
          liveTabs = liveTabs.map((item) =>
            item.site === site
              ? {
                  ...item,
                  surface_mode: mode,
                  placement: mode === "window" ? "detached" : "embedded",
                }
              : item,
          );
          return {
            ok: true,
            data: {
              supported: true,
              status: "dispatched",
              site,
              surface_mode: mode,
              placement: mode === "window" ? "detached" : "embedded",
              presentation: mode === "window" ? "detached" : "embedded",
            },
          };
        }
        if (action === "campus_web_close_context") {
          liveTabs = liveTabs.filter((item) => item.site !== payload.site);
          return { ok: true, data: { status: "closed", site: payload.site } };
        }
        if (action === "campus_web_ack_tabs") {
          const ids = new Set((payload.ids as string[]) || []);
          pendingTabs = pendingTabs.filter((item) => !ids.has(item.id));
          return { ok: true, data: { status: "acked", count: ids.size } };
        }
        if (action === "detail") {
          return {
            ok: true,
            data: {
              course_id: String(payload.course_id),
              id: String(payload.assignment_id),
              name: "LTI 实验报告",
              html_url: "https://oc.sjtu.edu.cn/courses/10/assignments/20",
              submission_types: ["external_tool"],
            },
          };
        }
        if (action === "open_external") {
          return { ok: true, data: { status: "opened" } };
        }
        if (action === "open_external_assignment") {
          return {
            ok: true,
            data: {
              verified: false,
              status: "requires_external_submission",
              message: "已打开",
              submission_type: "external_tool",
              submission_id: null,
              submitted_at: null,
              attempt: null,
              attachments: [],
              workflow_state: null,
            },
          };
        }
        return { ok: true, data: {} };
      },
    );
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("loads the browser once and preserves both initial link requests", async () => {
    render(<BrowserLauncher />);
    expect(bridgeCalls).toHaveLength(0);
    const urls = [
      "https://oc.sjtu.edu.cn/courses/1",
      "https://oc.sjtu.edu.cn/courses/2",
    ];
    let opened: ReturnType<typeof openExternal>[] = [];
    act(() => {
      opened = urls.map((url) => openExternal(url));
    });
    await screen.findByRole("dialog", { name: "内置浏览器" });
    expect((await Promise.all(opened)).map((result) => result.status)).toEqual([
      "opened_builtin",
      "opened_builtin",
    ]);
    expect(
      bridgeCalls
        .filter((c) => c.action === "campus_web_navigate")
        .map((c) => c.payload.url),
    ).toEqual(urls);
  });

  it("opens external links in a popped-up multi-tab built-in browser instead of system browser", async () => {
    render(<InAppBrowserModal />);

    await act(async () => {
      const result = await openExternal("https://oc.sjtu.edu.cn/courses/1");
      expect(result.status).toBe("opened_builtin");
    });

    const dialog = await screen.findByRole("dialog", { name: "内置浏览器" });
    expect(dialog).toBeTruthy();
    expect(bridgeCalls.some((c) => c.action === "open_external")).toBe(false);

    const navCalls = bridgeCalls.filter(
      (c) => c.action === "campus_web_navigate",
    );
    expect(navCalls).toHaveLength(1);
    expect(navCalls[0].payload.url).toBe("https://oc.sjtu.edu.cn/courses/1");
    expect(String(navCalls[0].payload.site)).toMatch(/^tab_[a-z0-9]+$/);

    // Clicking a second link opens a second tab without overwriting the first.
    await act(async () => {
      await openExternal("https://github.com/example/docs");
    });

    const tabs = await screen.findAllByRole("tab");
    expect(tabs).toHaveLength(2);
    expect(tabs[1].getAttribute("aria-selected")).toBe("true");
    expect((screen.getByLabelText("网页地址") as HTMLInputElement).value).toBe(
      "https://github.com/example/docs",
    );

    // Switching back to Tab 1 activates it cleanly.
    fireEvent.click(tabs[0]);
    expect(tabs[0].getAttribute("aria-selected")).toBe("true");
    await waitFor(() =>
      expect(
        bridgeCalls.some(
          (c) =>
            c.action === "campus_web_activate" &&
            c.payload.site === navCalls[0].payload.site,
        ),
      ).toBe(true),
    );
  });

  it("supports creating a new blank tab (+), navigating via address bar, and closing tabs", async () => {
    render(<InAppBrowserModal />);

    await act(async () => {
      await openExternal("https://example.edu/first");
    });

    fireEvent.click(await screen.findByRole("button", { name: "新建页面" }));
    expect(
      await screen.findByText("新标签页", { selector: "h3" }),
    ).toBeTruthy();

    const addressInput = screen.getByLabelText("网页地址") as HTMLInputElement;
    fireEvent.change(addressInput, { target: { value: "docs.python.org/3/" } });
    fireEvent.submit(addressInput.closest("form")!);

    await waitFor(() => {
      const urls = bridgeCalls
        .filter(
          (c) =>
            c.action === "campus_web_navigate" && c.payload.action === "url",
        )
        .map((c) => c.payload.url);
      expect(urls).toContain("https://docs.python.org/3/");
    });

    // Reject dangerous javascript: URLs in address bar
    fireEvent.change(addressInput, {
      target: { value: "javascript:alert(1)" },
    });
    fireEvent.submit(addressInput.closest("form")!);
    expect(
      await screen.findByText("请输入有效的 HTTP 或 HTTPS 网页地址。"),
    ).toBeTruthy();

    // Closing modal closes active contexts
    fireEvent.click(screen.getByRole("button", { name: "关闭内置浏览器" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "内置浏览器" })).toBeNull(),
    );
    expect(
      bridgeCalls.filter((c) => c.action === "campus_web_close_context").length,
    ).toBeGreaterThanOrEqual(2);
  });

  it("opens target=_blank pending_tabs emitted from a webpage as new tabs and acknowledges them", async () => {
    render(<InAppBrowserModal />);

    await act(async () => {
      await openExternal("https://oc.sjtu.edu.cn/courses/1");
    });

    const firstSite = String(
      bridgeCalls.find((c) => c.action === "campus_web_navigate")!.payload.site,
    );
    pendingTabs.push({
      id: "blank-req-1",
      url: "https://example.edu/popup-article",
      source_site: firstSite,
      profile: "default",
    });

    await waitFor(
      () => {
        expect(screen.getAllByRole("tab")).toHaveLength(2);
      },
      { timeout: 3000 },
    );
    expect(
      bridgeCalls.some(
        (c) =>
          c.action === "campus_web_ack_tabs" &&
          Array.isArray(c.payload.ids) &&
          c.payload.ids.includes("blank-req-1"),
      ),
    ).toBe(true);
  });

  it("pops out to a standalone native window and supports explicit system browser handoff", async () => {
    render(<InAppBrowserModal />);

    await act(async () => {
      await openExternal("https://oc.sjtu.edu.cn/courses/99");
    });

    fireEvent.click(
      await screen.findByRole("button", { name: "独立窗口打开" }),
    );
    expect(await screen.findByText("页面已在独立窗口中打开")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "在系统浏览器打开" }));
    await waitFor(() =>
      expect(
        bridgeCalls.some(
          (c) =>
            c.action === "open_external" &&
            c.payload.url === "https://oc.sjtu.edu.cn/courses/99",
        ),
      ).toBe(true),
    );
  });

  it("falls back to system browser when native browser is unsupported and respects runWithSystemBrowser", async () => {
    render(<InAppBrowserModal />);

    await act(async () => {
      await runWithSystemBrowser(() =>
        openExternal("https://explicit.example/"),
      );
    });
    expect(
      bridgeCalls.some(
        (c) =>
          c.action === "open_external" &&
          c.payload.url === "https://explicit.example/",
      ),
    ).toBe(true);
    expect(screen.queryByRole("dialog", { name: "内置浏览器" })).toBeNull();

    supported = false;
    await act(async () => {
      const result = await openExternal("https://fallback.example/");
      expect(result.status).toBe("opened");
    });
    expect(
      bridgeCalls.some(
        (c) =>
          c.action === "open_external" &&
          c.payload.url === "https://fallback.example/",
      ),
    ).toBe(true);
    expect(screen.queryByRole("dialog", { name: "内置浏览器" })).toBeNull();
  });

  it("opens ExternalNavigationGuard anchor clicks directly in the built-in browser without confirmation dialog and supports secondary system-browser jump", async () => {
    render(
      <>
        <a href="https://example.edu/guide">查看指南</a>
        <ExternalNavigationGuard />
        <InAppBrowserModal />
      </>,
    );

    fireEvent.click(screen.getByText("查看指南"));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "内置浏览器" })).toBeTruthy(),
    );
    expect(screen.queryByRole("dialog", { name: "访问外部内容" })).toBeNull();
    expect(
      bridgeCalls.some(
        (c) =>
          c.action === "campus_web_navigate" &&
          c.payload.url === "https://example.edu/guide",
      ),
    ).toBe(true);

    // Clicking the toolbar button inside the built-in browser jumps to system browser.
    fireEvent.click(screen.getByRole("button", { name: "在系统浏览器打开" }));
    await waitFor(() =>
      expect(
        bridgeCalls.some(
          (c) =>
            c.action === "open_external" &&
            c.payload.url === "https://example.edu/guide",
        ),
      ).toBe(true),
    );

    // Assignment external tool also opens as a new tab in the built-in browser.
    await act(async () => {
      const result = await openExternalAssignment(10, 20);
      expect(result.status).toBe("requires_external_submission");
    });
    expect(screen.getAllByRole("tab")).toHaveLength(2);
    expect(
      bridgeCalls.some((c) => c.action === "open_external_assignment"),
    ).toBe(false);
    expect(
      bridgeCalls.some(
        (c) =>
          c.action === "campus_web_navigate" &&
          c.payload.url === "https://oc.sjtu.edu.cn/courses/10/assignments/20",
      ),
    ).toBe(true);
  });

  it("does not pollute shared profile windowProfiles on pop-out and sweeps orphaned closed tabs on reopen", async () => {
    render(<InAppBrowserModal />);

    await act(async () => {
      await openExternal("https://oc.sjtu.edu.cn/courses/77");
    });

    fireEvent.click(
      await screen.findByRole("button", { name: "独立窗口打开" }),
    );
    expect(await screen.findByText("页面已在独立窗口中打开")).toBeTruthy();

    // Popping out a built-in browser tab must NOT mark the shared business profile as detached.
    expect(browserWindowRequested("default")).toBe(false);

    // Simulate closing the modal while detached, then the user closing the standalone OS window.
    const poppedSite = liveTabs[0].site;
    fireEvent.click(screen.getByRole("button", { name: "关闭内置浏览器" }));
    liveTabs = liveTabs.map((item) =>
      item.site === poppedSite ? { ...item, visibility: "hidden" } : item,
    );

    // Reopening with a new link must automatically sweep the orphaned hidden tab context.
    await act(async () => {
      await openExternal("https://example.edu/reopened");
    });
    expect(
      bridgeCalls.some(
        (c) =>
          c.action === "campus_web_close_context" &&
          c.payload.site === poppedSite,
      ),
    ).toBe(true);
  });

  it("dispatches navigate before mount on cold start, updates provisional title, and ignores unrelated DOM mutations", async () => {
    render(<InAppBrowserModal />);

    await act(async () => {
      await openExternal("https://alpha.example.edu/start");
    });

    const firstNavIndex = bridgeCalls.findIndex(
      (c) => c.action === "campus_web_navigate",
    );
    const firstMountIndex = bridgeCalls.findIndex(
      (c) => c.action === "campus_web_mount" && c.payload.visible === true,
    );
    expect(firstNavIndex).toBeGreaterThanOrEqual(0);
    if (firstMountIndex >= 0) {
      expect(firstNavIndex).toBeLessThan(firstMountIndex);
    }

    // Navigating to a different URL via address bar immediately replaces stale title with new host.
    const addressInput = screen.getByLabelText("网页地址") as HTMLInputElement;
    fireEvent.change(addressInput, {
      target: { value: "https://beta.example.org/docs" },
    });
    fireEvent.submit(addressInput.closest("form")!);
    expect(screen.getByRole("tab").textContent).toContain("beta.example.org");

    // Unrelated DOM mutations inside document.body must NOT spam campus_web_mount.
    await new Promise((resolve) => window.setTimeout(resolve, 40));
    const mountCountBefore = bridgeCalls.filter(
      (c) => c.action === "campus_web_mount",
    ).length;
    const noise = document.createElement("div");
    noise.textContent = "streaming chat token";
    document.body.appendChild(noise);
    noise.textContent = "streaming chat token 2";
    await new Promise((resolve) => window.setTimeout(resolve, 40));
    noise.remove();
    const mountCountAfter = bridgeCalls.filter(
      (c) => c.action === "campus_web_mount",
    ).length;
    expect(mountCountAfter).toBe(mountCountBefore);
  });
});
