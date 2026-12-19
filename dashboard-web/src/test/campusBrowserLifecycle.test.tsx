// @vitest-environment jsdom
import { act, cleanup, render } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useCampusBrowserBridge } from "@/lib/useCampusBrowserBridge";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
let x = 600;
let visible = true;
const onStatus = vi.fn();
const onError = vi.fn();
function Panel({ active = true, site = "drive" }) {
  const viewport = useRef<HTMLDivElement>(null);
  useCampusBrowserBridge({
    viewport,
    active,
    site,
    profile: "default",
    onStatus,
    onError,
  });
  return <div ref={viewport} />;
}
const calls = (action: string) =>
  invoke.mock.calls.filter(([name]) => name === action);
const advance = async (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });

beforeEach(() => {
  vi.useFakeTimers();
  x = 600;
  visible = true;
  invoke.mockImplementation(async () => ({
    supported: true,
    sites: [],
    states: [],
  }));
  vi.spyOn(document, "hidden", "get").mockImplementation(() => !visible);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
    () => ({
      x,
      y: 100,
      width: 500,
      height: 600,
      top: 100,
      left: x,
      right: x + 500,
      bottom: 700,
      toJSON: () => ({}),
    }),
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
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it("状态读取不响应时只保留两条底层请求，并显示超时", async () => {
  invoke.mockImplementation((action: string) =>
    action === "campus_web_status"
      ? new Promise(() => {})
      : Promise.resolve({}),
  );
  render(<Panel />);
  await advance(6000);
  expect(calls("campus_web_status")).toHaveLength(1);
  await advance(60_000);
  expect(calls("campus_web_status")).toHaveLength(2);
  expect(onError).toHaveBeenCalled();
});
it("窄窗裁剪可见区域并传窗口尺寸，离屏隐藏保留有效矩形", async () => {
  render(<Panel />);
  await advance(1500);
  const initial = calls("campus_web_mount").at(-1)![1];
  expect(initial).toMatchObject({
    fit_content: true,
    viewport: { width: window.innerWidth, height: window.innerHeight },
    visible: true,
  });
  expect(initial.rect.x + initial.rect.width).toBeLessThanOrEqual(
    window.innerWidth,
  );
  x = window.innerWidth + 100;
  window.dispatchEvent(new Event("resize"));
  await advance(50);
  const hidden = calls("campus_web_mount").at(-1)![1];
  expect(hidden.visible).toBe(false);
  expect(hidden.rect.width).toBeGreaterThan(10);
  expect(hidden.rect.height).toBeGreaterThan(10);
});

it("挂载不响应时合并更新，隐藏请求可以越过卡住的可见请求", async () => {
  invoke.mockImplementation((action: string) =>
    action === "campus_web_mount"
      ? new Promise(() => {})
      : Promise.resolve({ supported: true }),
  );
  const view = render(<Panel />);
  await advance(6100);
  expect(calls("campus_web_mount")).toHaveLength(1);
  view.rerender(<Panel active={false} />);
  await advance(20_000);
  const mounts = calls("campus_web_mount");
  expect(mounts).toHaveLength(2);
  expect(mounts[1][1]).toMatchObject({ visible: false });
  expect(mounts[1][1].revision).toBeGreaterThan(mounts[0][1].revision);
});

it("旧挂载释放后只提交最新位置", async () => {
  let release: (() => void) | undefined;
  let count = 0;
  invoke.mockImplementation((action: string) =>
    action === "campus_web_mount" && ++count === 1
      ? new Promise<void>((resolve) => {
          release = resolve;
        })
      : Promise.resolve({ supported: true }),
  );
  render(<Panel />);
  await advance(50);
  x = 740;
  await advance(1100);
  x = 880;
  await advance(1100);
  expect(calls("campus_web_mount")).toHaveLength(1);
  await act(async () => {
    release?.();
  });
  expect(calls("campus_web_mount")).toHaveLength(2);
  expect(calls("campus_web_mount").at(-1)?.[1].rect.x).toBe(880);
});

it("切离后新帧与心跳保持隐藏，卸载后不再提交可见状态", async () => {
  const view = render(<Panel />);
  await advance(50);
  expect(calls("campus_web_mount").at(-1)?.[1].visible).toBe(true);
  const boundary = calls("campus_web_mount").length;
  view.rerender(<Panel active={false} />);
  await advance(1200);
  expect(
    calls("campus_web_mount").slice(boundary).length,
  ).toBeGreaterThanOrEqual(2);
  expect(
    calls("campus_web_mount")
      .slice(boundary)
      .every(([, payload]) => !payload.visible),
  ).toBe(true);
  view.unmount();
  const count = calls("campus_web_mount").length;
  await advance(5000);
  expect(calls("campus_web_mount")).toHaveLength(count);
});

it("页面隐藏时不轮询，重新可见后恢复读取", async () => {
  render(<Panel />);
  await advance(50);
  visible = false;
  const count = calls("campus_web_status").length;
  await advance(4000);
  expect(calls("campus_web_status")).toHaveLength(count);
  visible = true;
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(calls("campus_web_status")).toHaveLength(count + 1);
});

it("站点改变后丢弃旧读取结果，下一次轮询接受新结果", async () => {
  let resolve: ((value: unknown) => void) | undefined;
  invoke.mockImplementation((action: string) =>
    action === "campus_web_status"
      ? new Promise((done) => {
          resolve = done;
        })
      : Promise.resolve({}),
  );
  const view = render(<Panel />);
  await advance(50);
  view.rerender(<Panel site="survey" />);
  await act(async () => {
    resolve?.({ supported: true, marker: "old" });
  });
  expect(onStatus).not.toHaveBeenCalled();
  await advance(1500);
  await act(async () => {
    resolve?.({ supported: true, marker: "new" });
  });
  expect(onStatus).toHaveBeenCalledWith(
    { supported: true, marker: "new" },
    "survey",
  );
});

it("模态窗口遮盖时隐藏原生网页，关闭后恢复", async () => {
  render(<Panel />);
  await advance(50);
  const dialog = document.createElement("div");
  dialog.setAttribute("role", "dialog");
  await act(async () => {
    document.body.append(dialog);
  });
  await advance(50);
  expect(calls("campus_web_mount").at(-1)?.[1].visible).toBe(false);
  await act(async () => {
    dialog.remove();
  });
  await advance(50);
  expect(calls("campus_web_mount").at(-1)?.[1].visible).toBe(true);
});

it("切换站点后旧原生挂载的失败不污染新站点", async () => {
  let reject!: (reason: unknown) => void;
  let firstMount = true;
  invoke.mockImplementation((action: string) =>
    action === "campus_web_mount" && firstMount
      ? ((firstMount = false),
        new Promise((_, fail) => {
          reject = fail;
        }))
      : Promise.resolve({ supported: true }),
  );
  const view = render(<Panel />);
  await advance(50);
  view.rerender(<Panel site="community" />);
  await advance(50);
  await act(async () => {
    reject(new Error("旧云盘挂载失败"));
  });
  expect(onError).not.toHaveBeenCalled();
  expect(calls("campus_web_mount").at(-1)?.[1].site).toBe("community");
});

it("隐藏后旧原生挂载的超时不产生后台错误", async () => {
  invoke.mockImplementation((action: string) =>
    action === "campus_web_mount"
      ? new Promise(() => {})
      : Promise.resolve({ supported: true }),
  );
  const view = render(<Panel />);
  await advance(50);
  view.rerender(<Panel active={false} />);
  await advance(10_100);
  expect(onError).not.toHaveBeenCalled();
});

it("当前可见原生挂载的超时继续报告", async () => {
  invoke.mockImplementation((action: string) =>
    action === "campus_web_mount"
      ? new Promise(() => {})
      : Promise.resolve({ supported: true }),
  );
  render(<Panel />);
  await advance(10_100);
  expect(onError).toHaveBeenCalledWith(
    "网页面板未响应，请重新打开应用后重试。",
  );
});

it("切换站点再返回后仍忽略前一周期挂载失败", async () => {
  let reject!: (reason: unknown) => void;
  let firstMount = true;
  invoke.mockImplementation((action: string) =>
    action === "campus_web_mount" && firstMount
      ? ((firstMount = false),
        new Promise((_, fail) => {
          reject = fail;
        }))
      : Promise.resolve({ supported: true }),
  );
  const view = render(<Panel />);
  await advance(50);
  view.rerender(<Panel site="community" />);
  await advance(50);
  view.rerender(<Panel site="drive" />);
  await advance(50);
  await act(async () => {
    reject(new Error("第一周期挂载失败"));
  });
  expect(onError).not.toHaveBeenCalled();
  expect(calls("campus_web_mount").at(-1)?.[1].site).toBe("drive");
});

it.each(["detached", "external", "unavailable"])(
  "状态声明%s时不提交原生内嵌挂载",
  async (presentation) => {
    invoke.mockResolvedValue({ supported: true, presentation });
    render(<Panel />);
    await advance(3100);
    expect(calls("campus_web_mount")).toHaveLength(0);
    expect(onStatus).toHaveBeenCalled();
  },
);

it("能力尚未返回时不挂载，确认不支持后仍不挂载", async () => {
  let finish!: (value: unknown) => void;
  invoke.mockImplementation((action) =>
    action === "campus_web_status"
      ? new Promise((resolve) => {
          finish = resolve;
        })
      : Promise.resolve({}),
  );
  render(<Panel />);
  await advance(50);
  expect(calls("campus_web_mount")).toHaveLength(0);
  await act(async () => {
    finish({ supported: false });
  });
  await advance(1100);
  expect(calls("campus_web_mount")).toHaveLength(0);
});

it("服务原生控件隐藏仍支持重新嵌入，能力丢失时隐藏旧挂载", async () => {
  invoke.mockResolvedValue({
    supported: true,
    states: [{ placement: "hidden", visibility: "hidden" }],
  });
  render(<Panel />);
  await advance(50);
  expect(calls("campus_web_mount").at(-1)?.[1].visible).toBe(true);
  invoke.mockResolvedValue({ supported: false, presentation: "unavailable" });
  await advance(1500);
  const boundary = calls("campus_web_mount").length;
  await advance(1000);
  expect(
    calls("campus_web_mount")
      .slice(boundary)
      .every(([, args]) => !args.visible),
  ).toBe(true);
  expect(calls("campus_web_mount").at(-1)?.[1].visible).toBe(false);
});
