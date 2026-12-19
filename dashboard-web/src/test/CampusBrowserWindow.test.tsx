// @vitest-environment jsdom
import { useRef } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AIBrowserPanel } from "@/components/AIBrowserPanel";
import { CampusBrowserScreen } from "@/components/CampusBrowserScreen";
import { CampusWebView } from "@/components/CampusWebView";
import {
  browserProfilePresentation,
  browserWindowRequested,
  resetBrowserPresentationForTest,
} from "@/lib/campusBrowserPresentation";
import { useCampusBrowserBridge } from "@/lib/useCampusBrowserBridge";
import { act, cleanup, fireEvent, render, screen } from "@/test/render";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke, openExternal: vi.fn() }));
vi.mock("@/components/CampusFacilitiesView", () => ({
  CampusFacilitiesView: () => null,
}));
let states: Array<{
  profile: string;
  site: string;
  phase: string;
  host: string;
  url: string;
  placement: string;
  surface_mode: "window" | "embedded" | "hidden";
}>;
const snapshot = () => ({
  supported: true,
  presentation: "embedded" as const,
  sites: [
    { id: "questionnaire", label: "交大问卷", url: "https://wj.sjtu.edu.cn" },
  ],
  profiles: [
    { id: "default", label: "默认账户" },
    { id: "secondary", label: "备用账户" },
  ],
  states: states.map((item) => ({ ...item })),
});
const calls = (name: string) =>
  invoke.mock.calls.filter(([operation]) => operation === name);
const advance = async (ms = 50) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
function Harness({
  profile = "default",
  active = true,
}: {
  profile?: string;
  active?: boolean;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const browser = useCampusBrowserBridge({
    viewport,
    active,
    site: "questionnaire",
    profile,
    onStatus: () => {},
    onError: () => {},
  });
  return (
    <>
      <div ref={viewport} />
      <span>{browser.presentation}</span>
      <button type="button" onClick={() => void browser.present("window")}>
        独立窗口打开
      </button>
      <button type="button" onClick={() => void browser.present("embedded")}>
        回到侧栏
      </button>
    </>
  );
}
beforeEach(() => {
  vi.useFakeTimers();
  resetBrowserPresentationForTest();
  localStorage.clear();
  sessionStorage.clear();
  states = ["default", "secondary"].map((profile) => ({
    profile,
    site: "questionnaire",
    phase: "loaded",
    host: "wj.sjtu.edu.cn",
    url: "https://wj.sjtu.edu.cn/form?draft=1",
    placement: "embedded",
    surface_mode: "embedded",
  }));
  invoke.mockImplementation(async (name, args) => {
    if (name === "campus_web_present")
      states = states.map((item) =>
        item.profile === args.profile
          ? {
              ...item,
              phase: "loaded",
              placement: args.mode === "window" ? "detached" : args.mode,
              surface_mode: args.mode,
            }
          : item,
      );
    return snapshot();
  });
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
    x: 20,
    y: 100,
    width: 400,
    height: 300,
    top: 100,
    left: 20,
    right: 420,
    bottom: 400,
    toJSON: () => ({}),
  });
});
afterEach(() => {
  cleanup();
  resetBrowserPresentationForTest();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it("显式打开窗口后停止侧栏心跳，切页和卸载不隐藏浮窗", async () => {
  const view = render(<Harness />);
  await advance();
  expect(calls("campus_web_mount").at(-1)?.[1].visible).toBe(true);
  expect(calls("campus_web_present")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "独立窗口打开" }));
  const boundary = calls("campus_web_mount").length;
  await advance(3100);
  expect(browserWindowRequested("default")).toBe(true);
  expect(calls("campus_web_present").at(-1)?.[1]).toEqual({
    site: "questionnaire",
    profile: "default",
    mode: "window",
  });
  view.rerender(<Harness active={false} />);
  await advance();
  view.unmount();
  expect(calls("campus_web_mount")).toHaveLength(boundary);
});

it("窗口关闭仍保留独立模式，回到侧栏才恢复挂载且账户互不影响", async () => {
  states[0] = {
    ...states[0],
    placement: "hidden",
    surface_mode: "window",
    phase: "closed",
  };
  const view = render(<Harness />);
  await advance();
  expect(screen.getByText("detached")).toBeTruthy();
  expect(calls("campus_web_mount")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "回到侧栏" }));
  await advance();
  expect(calls("campus_web_mount").at(-1)?.[1]).toMatchObject({
    profile: "default",
    visible: true,
  });
  view.rerender(<Harness profile="secondary" />);
  await advance();
  expect(calls("campus_web_mount").at(-1)?.[1]).toMatchObject({
    profile: "secondary",
    visible: true,
  });
});

it("问卷窗口关闭后显式重新打开，保留地址且不再次导航", async () => {
  const view = render(
    <AIBrowserPanel
      websiteRequest={{ site: "questionnaire", profile: "default" }}
      busy={false}
      onClose={() => {}}
    />,
  );
  await advance();
  fireEvent.click(screen.getByRole("button", { name: "独立窗口打开" }));
  await advance();
  expect(screen.getByText("网页已在独立窗口打开")).toBeTruthy();
  const boundary = calls("campus_web_mount").length;
  states[0] = {
    ...states[0],
    phase: "closed",
    placement: "hidden",
    surface_mode: "window",
  };
  await advance(1500);
  fireEvent.click(screen.getByRole("button", { name: "重新打开窗口" }));
  await advance();
  expect(calls("campus_web_present")).toHaveLength(2);
  expect(calls("campus_web_open")).toHaveLength(1);
  expect(
    (screen.getByRole("textbox", { name: "当前网页地址" }) as HTMLInputElement)
      .value,
  ).toContain("draft=1");
  view.unmount();
  expect(calls("campus_web_mount")).toHaveLength(boundary);
});

it("全屏网页改为独立窗口后返回不会发送隐藏，窗口关闭可重开", async () => {
  const view = render(
    <CampusBrowserScreen site="questionnaire" inline onClose={() => {}} />,
  );
  await advance();
  fireEvent.click(screen.getByRole("button", { name: "独立窗口打开" }));
  await advance();
  const boundary = calls("campus_web_mount").length;
  states[0] = {
    ...states[0],
    phase: "closed",
    placement: "hidden",
    surface_mode: "window",
  };
  await advance(1500);
  expect(screen.getByText("独立窗口已关闭")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "重新打开窗口" }));
  await advance();
  view.unmount();
  expect(calls("campus_web_mount")).toHaveLength(boundary);
});

it("校内网页首次明确打开窗口先导航，切回侧栏沿用当前地址", async () => {
  states[0] = { ...states[0], site: "drive" };
  render(<CampusWebView />);
  await advance();
  fireEvent.click(screen.getByRole("button", { name: "独立窗口打开" }));
  await advance();
  expect(calls("campus_web_open").at(-1)?.[1]).toEqual({
    site: "questionnaire",
    profile: "default",
  });
  expect(calls("campus_web_present").at(-1)?.[1].mode).toBe("window");
});

it("展示模式按指定账户解释，另一账户的独立窗口不影响嵌入", () => {
  states[0] = {
    ...states[0],
    placement: "hidden",
    surface_mode: "window",
    phase: "closed",
  };
  expect(browserProfilePresentation(snapshot(), "default")).toBe("detached");
  expect(browserProfilePresentation(snapshot(), "secondary")).toBe("embedded");
  states[1] = { ...states[1], placement: "hidden", surface_mode: "embedded" };
  expect(
    browserProfilePresentation(
      { ...snapshot(), presentation: "detached" },
      "secondary",
    ),
  ).toBe("embedded");
});

it("窗口切换失败回滚展示模式并恢复侧栏挂载", async () => {
  invoke.mockImplementation(async (name) => {
    if (name === "campus_web_present") throw new Error("窗口创建失败");
    return snapshot();
  });
  render(<Harness />);
  await advance();
  fireEvent.click(screen.getByRole("button", { name: "独立窗口打开" }));
  await advance(1500);
  expect(browserWindowRequested("default")).toBe(false);
  expect(screen.getByText("embedded")).toBeTruthy();
  expect(calls("campus_web_mount").at(-1)?.[1].visible).toBe(true);
});

it("预览桥展示切换保持原地址，迟到mount不改变独立模式", async () => {
  const bridge = createPreviewBridge();
  const open = await bridge.invoke<{ url: string }>("campus_web_open", {
    site: "questionnaire",
    profile: "default",
  });
  expect(open.ok).toBe(true);
  const result = await bridge.invoke<{
    presentation: string;
    states: typeof states;
  }>("campus_web_present", {
    site: "questionnaire",
    profile: "default",
    mode: "window",
  });
  if (!result.ok || !open.ok) throw new Error("预览网页未打开");
  expect(result.data?.presentation).toBe("detached");
  expect(result.data?.states[0]).toMatchObject({
    surface_mode: "window",
    placement: "detached",
    url: open.data?.url,
  });
  await bridge.invoke("campus_web_mount", {
    profile: "default",
    visible: false,
  });
  const next = await bridge.invoke<{ states: typeof states }>(
    "campus_web_status",
  );
  if (!next.ok) throw new Error("预览状态未取得");
  expect(next.data?.states[0].surface_mode).toBe("window");
});
