// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AIBrowserPanel } from "@/components/AIBrowserPanel";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
beforeEach(() => {
  localStorage.clear();
  invoke.mockImplementation(
    async (name: string, args: Record<string, unknown>) => {
      if (name === "campus_web_access") return { mode: args.mode };
      return {
        supported: true,
        access_mode: "full",
        sites: [
          { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn" },
        ],
        states: [
          {
            profile: "default",
            site: "drive",
            phase: "loaded",
            host: "pan.sjtu.edu.cn",
            url: "https://pan.sjtu.edu.cn/files",
            auth: "signed_in",
            quality: { controls: 12, has_text: true },
          },
        ],
      };
    },
  );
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
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it("keeps typed address through status polling and submits the user's URL", async () => {
  render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  const input = screen.getByLabelText("当前网页地址") as HTMLInputElement;
  await waitFor(() =>
    expect(input.value).toBe("https://pan.sjtu.edu.cn/files"),
  );
  expect(input.readOnly).toBe(false);
  fireEvent.focus(input);
  fireEvent.change(input, {
    target: { value: "wj.sjtu.edu.cn/questionnaire/list" },
  });
  vi.useFakeTimers();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1500);
  });
  expect(input.value).toBe("wj.sjtu.edu.cn/questionnaire/list");
  vi.useRealTimers();
  fireEvent.submit(screen.getByRole("form", { name: "网页地址跳转" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_navigate", {
      site: "drive",
      profile: "default",
      action: "url",
      url: "wj.sjtu.edu.cn/questionnaire/list",
    }),
  );
});
it("Escape restores live address and invalid URL feedback keeps the draft", async () => {
  render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  const input = screen.getByLabelText("当前网页地址") as HTMLInputElement;
  await waitFor(() =>
    expect(input.value).toBe("https://pan.sjtu.edu.cn/files"),
  );
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "wrong" } });
  fireEvent.keyDown(input, { key: "Escape" });
  expect(input.value).toBe("https://pan.sjtu.edu.cn/files");
  invoke.mockRejectedValueOnce(new Error("请输入有效的交大网页地址。"));
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "wrong" } });
  fireEvent.submit(screen.getByRole("form", { name: "网页地址跳转" }));
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toContain("有效"),
  );
  expect(input.value).toBe("wrong");
});
it("shows live identity and desktop policy without cloud binding confusion", async () => {
  render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  await waitFor(() =>
    expect(screen.getByRole("status").getAttribute("aria-label")).toContain(
      "已登录",
    ),
  );
  await waitFor(() =>
    expect(
      (screen.getByLabelText("当前网页地址") as HTMLInputElement).value,
    ).toBe("https://pan.sjtu.edu.cn/files"),
  );
  expect(screen.queryByLabelText("浏览器账户")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "浏览器选项" }));
  expect((screen.getByLabelText("完全访问") as HTMLInputElement).checked).toBe(
    true,
  );
  fireEvent.click(screen.getByLabelText("先确认后执行"));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_access", {
      mode: "confirm",
    }),
  );
});
it("keeps browser in the side panel and hides it when the workspace leaves", async () => {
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
  const view = render(<AIBrowserPanel onClose={() => {}} busy={true} />);
  expect(screen.queryByLabelText("弹出浏览器")).toBeNull();
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({ visible: true, detached: false }),
    ),
  );
  view.rerender(
    <AIBrowserPanel active={false} onClose={() => {}} busy={true} />,
  );
  await waitFor(() =>
    expect(invoke).toHaveBeenLastCalledWith(
      "campus_web_mount",
      expect.objectContaining({ visible: false, detached: false }),
    ),
  );
  view.unmount();
  await waitFor(() =>
    expect(invoke).toHaveBeenLastCalledWith(
      "campus_web_mount",
      expect.objectContaining({ visible: false, detached: false }),
    ),
  );
});

it("accepts an HTTP address without rewriting its scheme", async () => {
  render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  const input = screen.getByLabelText("当前网页地址") as HTMLInputElement;
  await waitFor(() => expect(input.value).toContain("pan.sjtu.edu.cn"));
  fireEvent.focus(input);
  fireEvent.change(input, {
    target: { value: "http://localhost:8080/view?q=1#section" },
  });
  fireEvent.submit(screen.getByRole("form", { name: "网页地址跳转" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_navigate", {
      site: "drive",
      profile: "default",
      action: "url",
      url: "http://localhost:8080/view?q=1#section",
    }),
  );
  expect(input.value).toBe("http://localhost:8080/view?q=1#section");
});

it("renews native bounds when the panel only moves and stops showing after unmount", async () => {
  let x = 600;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
    () => ({
      x,
      y: 100,
      width: 500,
      height: 600,
      top: 100,
      left: x,
      bottom: 700,
      right: x + 500,
      toJSON: () => ({}),
    }),
  );
  vi.useFakeTimers();
  const view = render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(50);
  });
  const mounts = () =>
    invoke.mock.calls.filter(([name]) => name === "campus_web_mount");
  expect(mounts().at(-1)?.[1]).toEqual(
    expect.objectContaining({
      visible: true,
      rect: expect.objectContaining({ x: 600 }),
      lease_ms: 4000,
    }),
  );
  x = 840;
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1100);
  });
  expect(mounts().at(-1)?.[1]).toEqual(
    expect.objectContaining({
      visible: true,
      rect: expect.objectContaining({ x: 840 }),
      lease_ms: 4000,
    }),
  );
  view.unmount();
  const callsAfterUnmount = mounts().length;
  expect(mounts().at(-1)?.[1].visible).toBe(false);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5000);
  });
  expect(mounts()).toHaveLength(callsAfterUnmount);
});

it("offers community reading in the existing AI browser and hides the native viewport", async () => {
  localStorage.setItem("sjtu.ai.browser-site", "community");
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status")
      return { status: "needs_login", authorized: false };
    return {
      supported: true,
      sites: [
        {
          id: "community",
          label: "水源社区",
          url: "https://shuiyuan.sjtu.edu.cn/",
        },
      ],
      states: [
        {
          profile: "default",
          site: "community",
          phase: "loaded",
          host: "shuiyuan.sjtu.edu.cn",
          auth: "unknown",
        },
      ],
    };
  });
  render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  fireEvent.click(await screen.findByRole("button", { name: "社区阅读" }));
  expect(await screen.findByText("需要在水源官方页面登录")).toBeTruthy();
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({ visible: false }),
    ),
  );
  expect(screen.getByLabelText("内嵌校内网页").hasAttribute("hidden")).toBe(
    true,
  );
  fireEvent.click(screen.getByRole("button", { name: "打开水源登录页" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_open", {
      site: "community",
      profile: "default",
    }),
  );
  expect(screen.getByLabelText("内嵌校内网页")).toBeTruthy();
});

it("switches from community reading when the AI opens another campus platform", async () => {
  localStorage.setItem("sjtu.ai.browser-site", "community");
  let currentSite = "community";
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status")
      return { status: "needs_login", authorized: false };
    return {
      supported: true,
      sites: [
        {
          id: "community",
          label: "水源社区",
          url: "https://shuiyuan.sjtu.edu.cn/",
        },
        {
          id: "questionnaire",
          label: "交大问卷",
          url: "https://wj.sjtu.edu.cn/",
        },
      ],
      states: [
        {
          profile: "default",
          site: currentSite,
          phase: "loaded",
          host:
            currentSite === "community"
              ? "shuiyuan.sjtu.edu.cn"
              : "wj.sjtu.edu.cn",
          auth: "unknown",
        },
      ],
    };
  });
  vi.useFakeTimers();
  render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(50);
  });
  fireEvent.click(screen.getByRole("button", { name: "社区阅读" }));
  await act(async () => {
    await vi.advanceTimersByTimeAsync(50);
  });
  expect(screen.getByText("需要在水源官方页面登录")).toBeTruthy();
  currentSite = "questionnaire";
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1550);
  });
  expect(screen.queryByLabelText("水源社区阅读")).toBeNull();
  expect(screen.getByLabelText("内嵌校内网页")).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "选择校内平台" }).textContent,
  ).toContain("交大问卷");
});

it("navigates directly to a community source with the existing URL command", async () => {
  const topic = {
    topic_id: 123,
    title: "合成原文导航",
    url: "https://shuiyuan.sjtu.edu.cn/t/123/2",
    author: "synthetic",
    created_at: "2026-12-08T00:00:00Z",
    posts_count: 2,
  };
  localStorage.setItem("sjtu.ai.browser-site", "community");
  invoke.mockImplementation(
    async (name: string, args: Record<string, unknown>) => {
      if (name === "shuiyuan_status")
        return { status: "connected", authorized: true };
      if (name === "shuiyuan_list")
        return { topics: [topic], has_more: false, truncated: false };
      if (name === "campus_web_open" && "url" in args)
        throw new Error("请求包含不支持的参数。");
      return {
        supported: true,
        sites: [
          {
            id: "community",
            label: "水源社区",
            url: "https://shuiyuan.sjtu.edu.cn/",
          },
        ],
        states: [
          {
            profile: "default",
            site: "community",
            phase: "loaded",
            host: "shuiyuan.sjtu.edu.cn",
            auth: "signed_in",
          },
        ],
      };
    },
  );
  render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  fireEvent.click(await screen.findByRole("button", { name: "社区阅读" }));
  fireEvent.click(await screen.findByRole("button", { name: "原始链接" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_navigate", {
      site: "community",
      profile: "default",
      action: "url",
      url: topic.url,
    }),
  );
  expect(
    invoke.mock.calls.some(
      ([name, args]) => name === "campus_web_open" && "url" in args,
    ),
  ).toBe(false);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByLabelText("内嵌校内网页").hasAttribute("hidden")).toBe(
    false,
  );
});
