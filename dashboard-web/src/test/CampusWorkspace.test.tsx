// @vitest-environment jsdom
import { useEffect, useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CampusWorkspace } from "@/components/CampusWorkspace";
import {
  type AIWebsiteRequest,
  aiWebsiteEvent,
  queueAIWebsite,
  requestAIWebsite,
  requestCampusBrowser,
  takeAIWebsite,
} from "@/lib/aiWebsiteNavigation";
import {
  campusPanelBounds,
  clampCampusPanelWidth,
  useCampusSidePanel,
} from "@/lib/campusSidePanel";
import { requestFacilities } from "@/lib/facilityMonitorNavigation";
import { act, cleanup, fireEvent, render, screen } from "@/test/render";

const lifecycle = vi.hoisted(() => ({
  mounted: vi.fn(),
  unmounted: vi.fn(),
  navigated: vi.fn(),
}));
vi.mock("@/components/AIBrowserPanel", () => ({
  AIBrowserPanel: ({
    active,
    websiteRequest,
    onWebsiteChange,
  }: {
    active: boolean;
    websiteRequest: AIWebsiteRequest | null;
    onWebsiteChange: (selection: AIWebsiteRequest) => void;
  }) => {
    const [draft, setDraft] = useState("");
    useEffect(() => {
      lifecycle.mounted();
      return () => {
        lifecycle.unmounted();
      };
    }, []);
    useEffect(() => {
      if (websiteRequest) lifecycle.navigated(websiteRequest);
    }, [websiteRequest]);
    return (
      <section aria-label="网页实例" data-active={active}>
        <button
          type="button"
          onClick={() =>
            onWebsiteChange({ site: "drive", profile: "secondary" })
          }
        >
          切换到另一账户
        </button>
        <input
          aria-label="网页草稿"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
      </section>
    );
  },
}));
vi.mock("@/components/CampusFacilitiesView", () => ({
  CampusFacilitiesView: ({ profile }: { profile: string }) => (
    <section aria-label="设施任务" data-profile={profile}>
      我的监测
    </section>
  ),
}));
function BusinessPage() {
  const [view, setView] = useState("课程资料");
  const panel = useCampusSidePanel();
  return (
    <main>
      <h1>{view}</h1>
      <button type="button" onClick={() => setView("作业中心")}>
        切换业务页
      </button>
      <button type="button" onClick={panel.toggleBrowser}>
        打开浏览器
      </button>
      <input aria-label="业务草稿" />
    </main>
  );
}
function Harness() {
  return (
    <CampusWorkspace>
      <BusinessPage />
    </CampusWorkspace>
  );
}
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.clearAllMocks();
  vi.stubGlobal("innerWidth", 1280);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("非 AI 页面打开网站保持业务页与草稿，跨页面保持唯一网页实例", () => {
  render(<Harness />);
  const input = screen.getByLabelText("业务草稿");
  fireEvent.change(input, { target: { value: "课程笔记" } });
  act(() => requestAIWebsite("library_seat", "secondary"));
  expect(screen.getByRole("heading", { name: "课程资料" })).toBeTruthy();
  expect((input as HTMLInputElement).value).toBe("课程笔记");
  expect(lifecycle.navigated).toHaveBeenCalledWith({
    site: "library_seat",
    profile: "secondary",
  });
  fireEvent.change(screen.getByLabelText("网页草稿"), {
    target: { value: "座位筛选" },
  });
  fireEvent.click(screen.getByRole("button", { name: "切换业务页" }));
  expect(screen.getByRole("heading", { name: "作业中心" })).toBeTruthy();
  expect(lifecycle.mounted).toHaveBeenCalledTimes(1);
  expect(lifecycle.unmounted).not.toHaveBeenCalled();
  expect((screen.getByLabelText("网页草稿") as HTMLInputElement).value).toBe(
    "座位筛选",
  );
});
it("收起仅隐藏网页，重开保持同一实例与导航请求", () => {
  render(<Harness />);
  act(() => requestAIWebsite("library"));
  fireEvent.change(screen.getByLabelText("网页草稿"), {
    target: { value: "待提交检索" },
  });
  fireEvent.click(screen.getByRole("button", { name: "关闭校园侧栏" }));
  expect(screen.queryByRole("complementary", { name: "校园侧栏" })).toBeNull();
  expect(
    document
      .querySelector('[aria-label="网页实例"]')
      ?.getAttribute("data-active"),
  ).toBe("false");
  fireEvent.click(screen.getByRole("button", { name: "打开浏览器" }));
  expect((screen.getByLabelText("网页草稿") as HTMLInputElement).value).toBe(
    "待提交检索",
  );
  expect(lifecycle.mounted).toHaveBeenCalledTimes(1);
  expect(lifecycle.navigated).toHaveBeenCalledTimes(1);
});
it("关闭后把焦点还给入口，Escape 尊重组合输入和已处理事件", () => {
  render(<Harness />);
  const trigger = screen.getByRole("button", { name: "打开浏览器" });
  trigger.focus();
  fireEvent.click(trigger);
  fireEvent.keyDown(window, { key: "Escape", isComposing: true });
  expect(screen.getByRole("complementary", { name: "校园侧栏" })).toBeTruthy();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(screen.queryByRole("complementary", { name: "校园侧栏" })).toBeNull();
  expect(document.activeElement).toBe(trigger);
});
it("通知入口在原业务页打开设施面板，保留网页实例和所选账户", () => {
  render(<Harness />);
  act(() => requestAIWebsite("meeting", "secondary"));
  act(() => requestFacilities());
  expect(screen.getByRole("heading", { name: "课程资料" })).toBeTruthy();
  expect(
    screen
      .getByRole("region", { name: "设施任务" })
      .getAttribute("data-profile"),
  ).toBe("secondary");
  expect(
    screen
      .getByRole("tab", { name: "图书馆与会议室" })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(
    document
      .querySelector('[aria-label="网页实例"]')
      ?.getAttribute("data-active"),
  ).toBe("false");
  fireEvent.click(screen.getByRole("tab", { name: "浏览器" }));
  expect(lifecycle.mounted).toHaveBeenCalledTimes(1);
});
it("挂载前的兼容队列只被根宿主消费一次", () => {
  queueAIWebsite("canvas", "secondary");
  render(<Harness />);
  expect(lifecycle.navigated).toHaveBeenCalledTimes(1);
  expect(lifecycle.navigated).toHaveBeenCalledWith({
    site: "canvas",
    profile: "secondary",
  });
  expect(takeAIWebsite()).toBeNull();
});
it("浏览器中切换账户后设施面板沿用实际账户，不重发旧导航命令", () => {
  render(<Harness />);
  act(() => requestAIWebsite("drive"));
  fireEvent.click(screen.getByRole("button", { name: "切换到另一账户" }));
  act(() => requestFacilities());
  expect(
    screen
      .getByRole("region", { name: "设施任务" })
      .getAttribute("data-profile"),
  ).toBe("secondary");
  fireEvent.click(screen.getByRole("button", { name: "关闭校园侧栏" }));
  act(() => requestCampusBrowser());
  expect(lifecycle.navigated).toHaveBeenCalledTimes(1);
  expect(lifecycle.mounted).toHaveBeenCalledTimes(1);
});
it("无效网站事件与坏队列不会打开或覆盖当前网站", () => {
  sessionStorage.setItem("sjtu.ai.pending-website", "{bad");
  render(<Harness />);
  act(() =>
    window.dispatchEvent(
      new CustomEvent(aiWebsiteEvent, {
        detail: { site: "unknown", profile: "default" },
      }),
    ),
  );
  act(() =>
    window.dispatchEvent(
      new CustomEvent(aiWebsiteEvent, {
        detail: { site: "drive", profile: "third" },
      }),
    ),
  );
  expect(screen.queryByRole("complementary", { name: "校园侧栏" })).toBeNull();
  expect(lifecycle.mounted).not.toHaveBeenCalled();
  act(() => requestAIWebsite("drive"));
  act(() =>
    window.dispatchEvent(new CustomEvent(aiWebsiteEvent, { detail: null })),
  );
  expect(lifecycle.navigated).toHaveBeenCalledTimes(1);
});
it("存储不可读写时网站、设施事件和宽度调整仍工作", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("storage denied");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("storage denied");
  });
  vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => {
    throw new Error("storage denied");
  });
  render(<Harness />);
  act(() => requestAIWebsite("mail", "secondary"));
  expect(lifecycle.navigated).toHaveBeenCalledWith({
    site: "mail",
    profile: "secondary",
  });
  fireEvent.keyDown(
    screen.getByRole("separator", { name: "调整校园侧栏宽度" }),
    { key: "End" },
  );
  expect(
    screen
      .getByRole("separator", { name: "调整校园侧栏宽度" })
      .getAttribute("aria-valuenow"),
  ).toBe("560");
  act(() => requestFacilities());
  expect(screen.getByRole("region", { name: "设施任务" })).toBeTruthy();
});
it("记住宽度并在窗体缩小时 clamp，增大窗口恢复用户偏好", () => {
  localStorage.setItem("sjtu.campus.panel-width", "680");
  render(<Harness />);
  act(() => requestCampusBrowser());
  const separator = screen.getByRole("separator", { name: "调整校园侧栏宽度" });
  expect(separator.getAttribute("aria-valuenow")).toBe("560");
  vi.stubGlobal("innerWidth", 1050);
  fireEvent(window, new Event("resize"));
  expect(separator.getAttribute("aria-valuenow")).toBe("330");
  vi.stubGlobal("innerWidth", 1280);
  fireEvent(window, new Event("resize"));
  expect(separator.getAttribute("aria-valuenow")).toBe("560");
  fireEvent.keyDown(separator, { key: "Home" });
  expect(separator.getAttribute("aria-valuenow")).toBe("320");
  expect(localStorage.getItem("sjtu.campus.panel-width")).toBe("320");
});
it("宽度边界涵盖窄窗、异常存储数值和极小视口", () => {
  expect(campusPanelBounds(1280)).toEqual({ min: 320, max: 560 });
  expect(clampCampusPanelWidth(9999, 1280)).toBe(560);
  // 340px 主导航 + 8px 分隔条之后，仍为正文保留至少 372px。
  for (const viewport of [1000, 1280, 1440]) {
    expect(
      viewport - campusPanelBounds(viewport).max - 340 - 8,
    ).toBeGreaterThanOrEqual(372);
  }
  expect(clampCampusPanelWidth(Number.NaN, 1280)).toBe(500);
  expect(clampCampusPanelWidth(500, 300)).toBe(276);
  expect(clampCampusPanelWidth(500, 10)).toBe(1);
});
