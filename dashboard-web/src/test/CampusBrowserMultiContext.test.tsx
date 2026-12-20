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
import {
  campusBrowserFailure,
  campusBrowserPhase,
} from "@/lib/campusBrowserFailure";
import {
  browserProfilePresentation,
  browserWindowRequested,
  resetBrowserPresentationForTest,
  setBrowserWindowRequested,
} from "@/lib/campusBrowserPresentation";
import { presentCampusBrowser } from "@/lib/campusBrowserWindow";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
const library = {
  profile: "default",
  site: "library_seat",
  phase: "loaded",
  host: "libseat.sjtu.edu.cn",
  surface_mode: "embedded" as const,
};
const transcription = {
  profile: "default",
  site: "transcribe",
  phase: "loaded",
  host: "translate.sjtu.edu.cn",
  surface_mode: "window" as const,
};
const sites = [
  {
    id: "library_seat",
    label: "图书馆座位",
    url: "https://libseat.sjtu.edu.cn/",
  },
  {
    id: "transcribe",
    label: "交大转录",
    url: "https://translate.sjtu.edu.cn/",
  },
];
const capability = () => ({
  supported: true,
  sites,
  states: [library],
  contexts: [library, transcription],
});
beforeEach(() => {
  localStorage.clear();
  resetBrowserPresentationForTest();
  invoke.mockReset();
  invoke.mockImplementation(async () => capability());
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
  vi.unstubAllGlobals();
});

it("关闭另一业务不影响图书馆页面状态", () => {
  const status = {
    ...capability(),
    states: [{ ...transcription, phase: "closed" }],
    contexts: [library, { ...transcription, phase: "closed" }],
  };
  expect(campusBrowserPhase(status, "default", "library_seat")).toBe("loaded");
  expect(campusBrowserFailure(status, "default", "library_seat")).toBeNull();
  expect(campusBrowserFailure(status, "default", "transcribe")).toContain(
    "已关闭",
  );
  expect(
    browserProfilePresentation(status, "default", null, true, "library_seat"),
  ).toBe("embedded");
});

it("独立窗口请求只暂停同一业务的侧栏", () => {
  setBrowserWindowRequested("default", true, "transcribe");
  expect(browserWindowRequested("default", "transcribe")).toBe(true);
  expect(browserWindowRequested("default", "library_seat")).toBe(false);
  expect(browserWindowRequested("secondary", "transcribe")).toBe(false);
});

it("两个业务可分别打开窗口和恢复侧栏", async () => {
  invoke.mockResolvedValue({
    ...capability(),
    contexts: [{ ...library, surface_mode: "window" }, transcription],
  });
  await presentCampusBrowser("library_seat", "default", "window");
  setBrowserWindowRequested("default", true, "transcribe");
  invoke.mockResolvedValue(capability());
  await presentCampusBrowser("library_seat", "default", "embedded");
  expect(browserWindowRequested("default", "library_seat")).toBe(false);
  expect(browserWindowRequested("default", "transcribe")).toBe(true);
});

it("窗口切换失败只恢复该业务的旧状态", async () => {
  setBrowserWindowRequested("default", true, "transcribe");
  invoke.mockRejectedValue(new Error("native unavailable"));
  await expect(
    presentCampusBrowser("library_seat", "default", "window"),
  ).rejects.toThrow("native unavailable");
  expect(browserWindowRequested("default", "library_seat")).toBe(false);
  expect(browserWindowRequested("default", "transcribe")).toBe(true);
});

it("已打开页面在菜单切换，保留原页面并复用上下文", async () => {
  render(
    <AIBrowserPanel
      websiteRequest={{ site: "library_seat", profile: "default" }}
      onClose={() => {}}
      busy={false}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "浏览器选项" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "切换到交大转录" }),
  );
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_activate", {
      site: "transcribe",
      profile: "default",
    }),
  );
  expect(invoke).not.toHaveBeenCalledWith(
    "campus_web_navigate",
    expect.objectContaining({ site: "transcribe" }),
  );
});

it("隐藏业务由用户显式恢复侧栏，切页保留原展示模式", async () => {
  let status = {
    ...capability(),
    contexts: [library, { ...transcription, surface_mode: "hidden" }],
  };
  invoke.mockImplementation(async (name: string) => {
    if (name === "campus_web_present")
      status = {
        ...capability(),
        contexts: [library, { ...transcription, surface_mode: "embedded" }],
      };
    return status;
  });
  render(
    <AIBrowserPanel
      websiteRequest={{ site: "library_seat", profile: "default" }}
      onClose={() => {}}
      busy={false}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "浏览器选项" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "切换到交大转录" }),
  );
  await screen.findByText("网页已隐藏");
  expect(invoke).not.toHaveBeenCalledWith(
    "campus_web_present",
    expect.anything(),
  );
  fireEvent.click(screen.getByRole("button", { name: "回到侧栏" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_present", {
      site: "transcribe",
      profile: "default",
      mode: "embedded",
    }),
  );
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await waitFor(() => expect(screen.queryByText("网页已隐藏")).toBeNull());
  expect(invoke).not.toHaveBeenCalledWith(
    "campus_web_navigate",
    expect.objectContaining({ site: "transcribe" }),
  );
});

it.each([
  ["embedded", false],
  ["hidden", false],
  ["embedded", true],
] as const)(
  "旧 %s 快照切页不能覆盖刚打开的独立窗口（请求标记 %s）",
  async (surfaceMode, requestedWindow) => {
    let status = {
      ...capability(),
      contexts: [
        library,
        {
          ...transcription,
          surface_mode: surfaceMode as "embedded" | "hidden" | "window",
        },
      ],
    };
    invoke.mockImplementation(async (name: string) => {
      if (name === "campus_web_activate") status = capability();
      return status;
    });
    render(
      <AIBrowserPanel
        websiteRequest={{ site: "library_seat", profile: "default" }}
        onClose={() => {}}
        busy={false}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "浏览器选项" }));
    const switchPage = await screen.findByRole("button", {
      name: "切换到交大转录",
    });
    if (requestedWindow)
      act(() => setBrowserWindowRequested("default", true, "transcribe"));
    fireEvent.click(switchPage);
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "选择校内平台" }).textContent,
      ).toContain("交大转录"),
    );
    expect(invoke).toHaveBeenCalledWith("campus_web_activate", {
      site: "transcribe",
      profile: "default",
    });
    expect(invoke).not.toHaveBeenCalledWith(
      "campus_web_present",
      expect.anything(),
    );
    expect(invoke).not.toHaveBeenCalledWith("campus_web_open", {
      site: "transcribe",
      profile: "default",
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await screen.findByText("网页已在独立窗口打开");
    expect(invoke).not.toHaveBeenCalledWith(
      "campus_web_present",
      expect.anything(),
    );
  },
);

it("嵌入业务切页依靠挂载复用页面，不重复改变展示模式", async () => {
  invoke.mockResolvedValue({
    ...capability(),
    contexts: [library, { ...transcription, surface_mode: "embedded" }],
  });
  render(
    <AIBrowserPanel
      websiteRequest={{ site: "library_seat", profile: "default" }}
      onClose={() => {}}
      busy={false}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "浏览器选项" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "切换到交大转录" }),
  );
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: "选择校内平台" }).textContent,
    ).toContain("交大转录"),
  );
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({ site: "transcribe", detached: false }),
    ),
  );
  expect(invoke).not.toHaveBeenCalledWith(
    "campus_web_present",
    expect.anything(),
  );
});

it("后台业务存在时保持图书馆前景", async () => {
  invoke.mockResolvedValue({
    ...capability(),
    states: [transcription],
    foreground: { default: "library_seat" },
  });
  render(
    <AIBrowserPanel
      websiteRequest={{ site: "library_seat", profile: "default" }}
      onClose={() => {}}
      busy={false}
    />,
  );
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: "选择校内平台" }).textContent,
    ).toContain("图书馆座位"),
  );
  expect(invoke).not.toHaveBeenCalledWith("campus_web_open", {
    site: "transcribe",
    profile: "default",
  });
});

it("关闭非当前页面不关闭图书馆、不清除账户", async () => {
  render(
    <AIBrowserPanel
      websiteRequest={{ site: "library_seat", profile: "default" }}
      onClose={() => {}}
      busy={false}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "浏览器选项" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "关闭交大转录页面" }),
  );
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_close_context", {
      site: "transcribe",
      profile: "default",
    }),
  );
  expect(invoke).not.toHaveBeenCalledWith("campus_web_close_context", {
    site: "library_seat",
    profile: "default",
  });
  expect(invoke).not.toHaveBeenCalledWith(
    "campus_web_clear",
    expect.anything(),
  );
  expect(screen.getByRole("button", { name: "切换到图书馆座位" })).toBeTruthy();
});
