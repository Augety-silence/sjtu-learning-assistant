// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppUpdateNotice } from "@/components/AppUpdateNotice";
import { checkForUpdates, invoke, openExternal } from "@/lib/api";
import type { UpdateCheckResult } from "@/lib/types";
import type { AppUpdateDiscovery } from "@/lib/useAppUpdateDiscovery";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

vi.mock("@/lib/api", () => ({
  checkForUpdates: vi.fn(),
  invoke: vi.fn(),
  openExternal: vi.fn(),
}));
const available: UpdateCheckResult = {
  current_version: "2.1.6",
  latest_version: "2.1.7",
  update_available: true,
  automatic_install: true,
  release: { notes: "课程同步优化\n<img src=x onerror=alert(1)>" },
};
function discovery(result = available): AppUpdateDiscovery {
  return {
    result,
    checking: false,
    error: "",
    refresh: vi.fn().mockResolvedValue(undefined),
  };
}
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(invoke).mockResolvedValue({ phase: "idle", message: "" });
  vi.mocked(openExternal).mockResolvedValue(undefined as never);
});
afterEach(cleanup);

describe("应用更新徽标与说明", () => {
  it("发现新版才显示徽标，点击说明不自动安装并按纯文本显示摘要", async () => {
    const { container, rerender } = render(
      <AppUpdateNotice
        discovery={discovery({ ...available, update_available: false })}
      />,
    );
    expect(screen.queryByRole("button", { name: /发现新版本/ })).toBeNull();
    rerender(<AppUpdateNotice discovery={discovery()} />);
    fireEvent.click(
      screen.getByRole("button", { name: "发现新版本 2.1.7，查看更新" }),
    );
    expect(
      await screen.findByRole("dialog", { name: "更新至 2.1.7" }),
    ).toBeTruthy();
    expect(screen.getByText(/<img src=x onerror=alert\(1\)>/)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
    expect(checkForUpdates).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "关闭更新提示" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("只有明确更新操作才启动，重复点击不重发，取消后恢复入口", async () => {
    const state = discovery();
    let finish!: (value: UpdateCheckResult) => void;
    vi.mocked(checkForUpdates).mockReturnValue(
      new Promise<UpdateCheckResult>((resolve) => {
        finish = resolve;
      }),
    );
    render(<AppUpdateNotice discovery={state} />);
    fireEvent.click(screen.getByRole("button", { name: /发现新版本/ }));
    const update = screen.getByRole("button", { name: "更新并重启" });
    fireEvent.click(update);
    fireEvent.click(update);
    expect(checkForUpdates).toHaveBeenCalledTimes(1);
    let cancelled = false;
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "update_cancel") cancelled = true;
      return (
        cancelled
          ? { phase: "cancelled", message: "更新已取消" }
          : {
              phase: "downloading",
              message: "正在下载新版",
              received: 1,
              total: 10,
            }
      ) as never;
    });
    await act(async () => {
      finish({
        ...available,
        installation: { phase: "downloading", message: "正在下载新版" },
      });
    });
    fireEvent.click(await screen.findByRole("button", { name: "取消更新" }));
    await screen.findByText("更新已取消");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "更新并重启" })).toHaveProperty(
        "disabled",
        false,
      ),
    );
    expect(invoke).toHaveBeenCalledWith("update_cancel", {});
  });

  it("读取失败保留提示，手动重新检查，结果无新版后清除徽标", async () => {
    const state = { ...discovery(), error: "暂时无法确认最新版本" };
    const { rerender } = render(<AppUpdateNotice discovery={state} />);
    fireEvent.click(screen.getByRole("button", { name: /发现新版本/ }));
    expect(await screen.findByText(/已保留上次发现的版本/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "重新检查" }));
    expect(state.refresh).toHaveBeenCalledTimes(1);
    rerender(
      <AppUpdateNotice
        discovery={discovery({ ...available, update_available: false })}
      />,
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByRole("button", { name: /发现新版本/ })).toBeNull();
  });

  it("不能自动安装的环境提供官方发布页入口", async () => {
    render(
      <AppUpdateNotice
        discovery={discovery({ ...available, automatic_install: false })}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /发现新版本/ }));
    fireEvent.click(screen.getByRole("button", { name: "查看发布页" }));
    expect(openExternal).toHaveBeenCalledExactlyOnceWith(
      "https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest",
    );
    expect(checkForUpdates).not.toHaveBeenCalled();
  });
});
