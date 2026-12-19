// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CampusWorkspace } from "@/components/CampusWorkspace";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
vi.mock("@/components/CampusFacilitiesView", () => ({
  CampusFacilitiesView: () => <section>设施面板</section>,
}));
vi.mock("@/components/ShuiyuanPanel", () => ({
  ShuiyuanPanel: ({
    active,
    onOpenOfficial,
  }: {
    active: boolean;
    onOpenOfficial: () => void;
  }) => {
    const [draft, setDraft] = useState("");
    return (
      <section aria-label="合成社区阅读" data-active={active}>
        <input
          aria-label="合成搜索"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <button type="button" onClick={() => onOpenOfficial()}>
          合成官网入口
        </button>
      </section>
    );
  },
}));
function Harness() {
  return (
    <CampusWorkspace>
      <main>课程资料</main>
    </CampusWorkspace>
  );
}
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  localStorage.setItem("sjtu.campus.panel-open", "true");
  localStorage.setItem("sjtu.ai.browser-site", "community");
  invoke.mockReset();
  invoke.mockImplementation(async () => ({
    supported: true,
    states: [
      {
        profile: "default",
        site: "community",
        phase: "loaded",
        auth: "signed_in",
        host: "shuiyuan.sjtu.edu.cn",
      },
    ],
    sites: [{ id: "community", label: "水源社区" }],
  }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
    x: 600,
    y: 100,
    width: 500,
    height: 600,
    top: 100,
    left: 600,
    bottom: 700,
    right: 1100,
    toJSON() {},
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("顶部标签共用一个侧栏，离开浏览器后隐藏原生页面，社区搜索草稿连续", async () => {
  render(<Harness />);
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({ visible: true }),
    ),
  );
  fireEvent.click(screen.getByRole("tab", { name: "社区阅读" }));
  const input = screen.getByLabelText("合成搜索") as HTMLInputElement;
  fireEvent.change(input, { target: { value: "高数复习" } });
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({ visible: false }),
    ),
  );
  expect(
    screen.getAllByRole("complementary", { name: "校园侧栏" }),
  ).toHaveLength(1);
  fireEvent.click(screen.getByRole("tab", { name: "图书馆与会议室" }));
  expect(screen.queryByRole("region", { name: "合成社区阅读" })).toBeNull();
  fireEvent.click(screen.getByRole("tab", { name: "社区阅读" }));
  expect((screen.getByLabelText("合成搜索") as HTMLInputElement).value).toBe(
    "高数复习",
  );
  expect(
    screen.getByLabelText("合成社区阅读").getAttribute("data-active"),
  ).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "合成官网入口" }));
  expect(
    screen.getByRole("tab", { name: "浏览器" }).getAttribute("aria-selected"),
  ).toBe("true");
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_open", {
      site: "community",
      profile: "default",
    }),
  );
});
it("标签可用方向键切换，关闭后所有内容和原生挂载不可见", async () => {
  render(<Harness />);
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({ visible: true }),
    ),
  );
  const mountedAt = invoke.mock.calls.length;
  const browser = screen.getByRole("tab", { name: "浏览器" });
  browser.focus();
  fireEvent.keyDown(browser, { key: "ArrowRight" });
  const facilities = screen.getByRole("tab", { name: "图书馆与会议室" });
  expect(document.activeElement).toBe(facilities);
  expect(facilities.getAttribute("aria-selected")).toBe("true");
  fireEvent.keyDown(facilities, { key: "ArrowRight" });
  const community = screen.getByRole("tab", { name: "社区阅读" });
  expect(document.activeElement).toBe(community);
  expect(community.getAttribute("aria-selected")).toBe("true");
  const contentId = community.getAttribute("aria-controls");
  expect(document.getElementById(contentId!)).not.toBeNull();
  fireEvent.keyDown(community, { key: "Home" });
  expect(
    screen.getByRole("tab", { name: "浏览器" }).getAttribute("aria-selected"),
  ).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "关闭校园侧栏" }));
  expect(screen.queryByRole("complementary", { name: "校园侧栏" })).toBeNull();
  await act(async () => {});
  expect(invoke).toHaveBeenCalledWith(
    "campus_web_mount",
    expect.objectContaining({ visible: false }),
  );
  const afterLeaving = invoke.mock.calls
    .slice(mountedAt)
    .filter(([name]) => name === "campus_web_mount");
  expect(afterLeaving.length).toBeGreaterThan(0);
  expect(afterLeaving.every(([, payload]) => payload.visible === false)).toBe(
    true,
  );
});

it("切离浏览器后停止原生挂载心跳，保留组件供恢复", async () => {
  vi.useFakeTimers();
  render(<Harness />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(50);
  });
  fireEvent.click(screen.getByRole("tab", { name: "图书馆与会议室" }));
  await act(async () => {
    await vi.advanceTimersByTimeAsync(50);
  });
  const count = invoke.mock.calls.filter(
    ([name]) => name === "campus_web_mount",
  ).length;
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5000);
  });
  expect(
    invoke.mock.calls.filter(([name]) => name === "campus_web_mount"),
  ).toHaveLength(count);
  vi.useRealTimers();
});

it("键盘切离浏览器和关闭侧栏后不残留选项Portal", async () => {
  render(<Harness />);
  const browser = screen.getByRole("tab", { name: "浏览器" });
  fireEvent.click(screen.getByRole("button", { name: "浏览器选项" }));
  expect(screen.getByRole("dialog", { name: "浏览器选项" })).toBeTruthy();
  browser.focus();
  fireEvent.keyDown(browser, { key: "ArrowRight" });
  expect(screen.queryByRole("dialog", { name: "浏览器选项" })).toBeNull();
  fireEvent.click(browser);
  fireEvent.click(screen.getByRole("button", { name: "浏览器选项" }));
  expect(screen.getByRole("dialog", { name: "浏览器选项" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "关闭校园侧栏" }));
  expect(screen.queryByRole("dialog", { name: "浏览器选项" })).toBeNull();
});

it("能力检查未返回就关闭侧栏，迟到回执不创建原生挂载", async () => {
  let finish!: (value: unknown) => void;
  invoke.mockImplementation((action) =>
    action === "campus_web_status"
      ? new Promise((resolve) => {
          finish = resolve;
        })
      : Promise.resolve({}),
  );
  render(<Harness />);
  await waitFor(() => expect(invoke).toHaveBeenCalledWith("campus_web_status"));
  fireEvent.click(screen.getByRole("button", { name: "关闭校园侧栏" }));
  expect(screen.queryByRole("complementary", { name: "校园侧栏" })).toBeNull();
  await act(async () => {
    finish({ supported: true, sites: [], states: [] });
  });
  expect(
    invoke.mock.calls.filter(([name]) => name === "campus_web_mount"),
  ).toHaveLength(0);
});
