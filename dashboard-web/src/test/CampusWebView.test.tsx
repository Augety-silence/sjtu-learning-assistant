// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CampusWebView } from "@/components/CampusWebView";
import { aiWebsiteEvent, takeAIWebsite } from "@/lib/aiWebsiteNavigation";
import { invoke, openExternal } from "@/lib/api";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/lib/api", () => ({ invoke: vi.fn(), openExternal: vi.fn() }));
let supported = true;
function snapshot() {
  return {
    supported,
    profiles: [
      { id: "default", label: "默认账户" },
      { id: "secondary", label: "备用账户" },
    ],
    sites: [{ id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn/" }],
    states: [
      {
        profile: "default",
        site: "canvas",
        phase: "loaded",
        host: "oc.sjtu.edu.cn",
      },
    ],
    platform_scope: "macOS 14及以上实验入口；Windows暂使用系统浏览器。",
  };
}
beforeEach(() => {
  supported = true;
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  localStorage.clear();
  sessionStorage.clear();
  vi.resetAllMocks();
  vi.mocked(invoke).mockImplementation(
    async (name) =>
      (name === "campus_web_status"
        ? snapshot()
        : { status: "opening" }) as never,
  );
  vi.mocked(openExternal).mockResolvedValue({ status: "opened" });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
describe("校内网页实验入口", () => {
  it("按固定站点和账户交接AI侧栏，校园页不重复打开独立网页", async () => {
    const opened = vi.fn();
    window.addEventListener(aiWebsiteEvent, opened);
    try {
      render(<CampusWebView />);
      expect(
        screen.queryByText("默认账户与备用账户分别保存登录状态。"),
      ).toBeNull();
      fireEvent.click(await screen.findByText("在应用内打开"));
      expect(takeAIWebsite()).toEqual({ site: "canvas", profile: "default" });
      expect(opened).toHaveBeenCalledTimes(1);
      expect((opened.mock.calls[0][0] as CustomEvent).detail).toEqual({
        site: "canvas",
        profile: "default",
      });
      expect(
        vi
          .mocked(invoke)
          .mock.calls.some(([name]) => name === "campus_web_open"),
      ).toBe(false);
    } finally {
      window.removeEventListener(aiWebsiteEvent, opened);
    }
  });

  it("取消清除保留登录数据，确认只清除选中账户", async () => {
    render(<CampusWebView />);
    await screen.findByText("Canvas");
    fireEvent.click(screen.getByRole("button", { name: "清除网页登录态" }));
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(([name]) => name === "campus_web_clear"),
    ).toBe(false);
    fireEvent.change(screen.getByLabelText("网页登录账户"), {
      target: { value: "secondary" },
    });
    fireEvent.click(screen.getByRole("button", { name: "清除网页登录态" }));
    fireEvent.click(screen.getByRole("button", { name: "确认" }));
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_clear", {
        profile: "secondary",
        confirmed: true,
      }),
    );
  });
  it("切换页面后保留网页登录账户选择", async () => {
    const view = render(<CampusWebView />);
    await screen.findByText("Canvas");
    fireEvent.change(screen.getByLabelText("网页登录账户"), {
      target: { value: "secondary" },
    });
    view.unmount();
    render(<CampusWebView />);
    expect(
      (screen.getByLabelText("网页登录账户") as HTMLSelectElement).value,
    ).toBe("secondary");
  });
  it("不支持的平台提供经过确认的系统浏览器入口", async () => {
    supported = false;
    render(<CampusWebView />);
    await screen.findByText("Canvas");
    expect(screen.queryByText("在应用内打开")).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "在系统浏览器打开Canvas" }),
    );
    expect(openExternal).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "确认" }));
    await waitFor(() =>
      expect(openExternal).toHaveBeenCalledWith("https://oc.sjtu.edu.cn/"),
    );
  });
});

it("默认账户云盘提供登录自动连接入口，并显示实际本机状态", async () => {
  vi.mocked(invoke).mockImplementation(
    async (name) =>
      (name === "campus_web_status"
        ? {
            ...snapshot(),
            sites: [
              {
                id: "drive",
                label: "交大云盘",
                url: "https://pan.sjtu.edu.cn/",
              },
            ],
            cloud_connection: { status: "connected" },
          }
        : { status: "opening" }) as never,
  );
  render(<CampusWebView />);
  fireEvent.click(
    await screen.findByRole("button", { name: "登录并连接云盘" }),
  );
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_open", {
      site: "drive",
      profile: "default",
    }),
  );
  expect(
    screen.getByText("交大云盘已自动连接，无需复制 UserToken。"),
  ).toBeTruthy();
});

it("reads community from the existing campus entry and opens the original topic", async () => {
  vi.mocked(invoke).mockImplementation(async (name) => {
    if (name === "campus_web_status")
      return {
        ...snapshot(),
        sites: [
          {
            id: "community",
            label: "水源社区",
            url: "https://shuiyuan.sjtu.edu.cn/",
          },
        ],
      } as never;
    if (name === "shuiyuan_status")
      return { status: "connected", authorized: true } as never;
    if (name === "shuiyuan_list")
      return {
        topics: [
          {
            topic_id: 123,
            title: "合成校园话题",
            url: "https://shuiyuan.sjtu.edu.cn/t/123",
            author: "synthetic",
            created_at: "2026-12-08T00:00:00Z",
          },
        ],
        next_page: null,
        has_more: false,
      } as never;
    return { status: "opening" } as never;
  });
  render(<CampusWebView />);
  fireEvent.click(await screen.findByRole("button", { name: "读取社区内容" }));
  expect(takeAIWebsite()).toEqual({ site: "community", profile: "default" });
  expect(screen.queryByLabelText("水源社区阅读")).toBeNull();
  expect(
    vi.mocked(invoke).mock.calls.some(([name]) => name === "shuiyuan_list"),
  ).toBe(false);
});

it.each(["detached", "external"])(
  "原生能力为%s时保留官方网页入口而不交接内嵌AI侧栏",
  async (presentation) => {
    vi.mocked(invoke).mockImplementation(
      async (name) =>
        (name === "campus_web_status"
          ? {
              ...snapshot(),
              presentation,
              platform_scope: "Windows原生校园网页",
            }
          : { supported: true, presentation }) as never,
    );
    render(<CampusWebView />);
    fireEvent.click(
      await screen.findByRole("button", { name: "打开官方网页" }),
    );
    await screen.findByText(
      presentation === "external"
        ? "官方页面已在系统浏览器打开"
        : "官方页面已在独立窗口打开",
    );
    expect(invoke).toHaveBeenCalledWith("campus_web_open", {
      site: "canvas",
      profile: "default",
    });
    expect(takeAIWebsite()).toBeNull();
    expect(invoke).not.toHaveBeenCalledWith(
      "campus_web_mount",
      expect.anything(),
    );
    fireEvent.click(screen.getByRole("button", { name: "返回" }));
    expect(screen.queryByRole("dialog", { name: "Canvas" })).toBeNull();
  },
);
