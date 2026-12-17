// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppUpdateStatus } from "@/components/AppUpdateStatus";
import { invoke } from "@/lib/api";
import type { AppInstallationStatus } from "@/lib/types";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.resetAllMocks();
});
describe("自动更新状态", () => {
  it("展示官方下载进度并允许取消，不暴露下载路径", async () => {
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "update_cancel"
        ? { phase: "cancelled", message: "更新已取消" }
        : {
            phase: "downloading",
            message: "正在下载新版",
            received: 25,
            total: 100,
          },
    );
    render(<AppUpdateStatus />);
    await screen.findByText("正在下载新版");
    expect(screen.getByRole("progressbar").getAttribute("value")).toBe("25");
    fireEvent.click(screen.getByRole("button", { name: "取消更新" }));
    await screen.findByText("更新已取消");
    expect(invoke).toHaveBeenCalledWith("update_cancel", {});
  });
  it("安装阶段不允许取消", async () => {
    vi.mocked(invoke).mockResolvedValue({
      phase: "installing",
      message: "正在安装新版",
    });
    render(<AppUpdateStatus />);
    await screen.findByText("正在安装新版");
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("失败时保留错误说明", async () => {
    vi.mocked(invoke).mockResolvedValue({
      phase: "failed",
      message: "校验失败，原版本仍可使用",
    });
    render(<AppUpdateStatus />);
    await waitFor(() =>
      expect(screen.getByText("校验失败，原版本仍可使用")).toBeTruthy(),
    );
  });

  it("确认取消后不被先前轮询的迟到进度覆盖", async () => {
    let finish!: (value: AppInstallationStatus) => void;
    vi.mocked(invoke).mockImplementation((action) =>
      action === "update_cancel"
        ? Promise.resolve({ phase: "cancelled", message: "更新已取消" })
        : new Promise<AppInstallationStatus>((resolve) => {
            finish = resolve;
          }),
    );
    render(
      <AppUpdateStatus
        initial={{ phase: "downloading", message: "正在下载新版" }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "取消更新" }));
    await screen.findByText("更新已取消");
    await act(async () => {
      finish({ phase: "preparing", message: "迟到的准备进度" });
    });
    expect(screen.getByText("更新已取消")).toBeTruthy();
    expect(screen.queryByText("迟到的准备进度")).toBeNull();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([action]) => action === "update_status"),
    ).toHaveLength(1);
  });

  it("取消回执仍在下载时继续观察实际取消结果", async () => {
    let finish!: (value: AppInstallationStatus) => void;
    let polls = 0;
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "update_cancel")
        return Promise.resolve({
          phase: "downloading",
          message: "正在取消下载",
        });
      polls += 1;
      return polls === 1
        ? new Promise<AppInstallationStatus>((resolve) => {
            finish = resolve;
          })
        : Promise.resolve({ phase: "cancelled", message: "更新已取消" });
    });
    render(
      <AppUpdateStatus
        initial={{ phase: "downloading", message: "正在下载新版" }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "取消更新" }));
    await screen.findByText("更新已取消");
    await act(async () => {
      finish({ phase: "downloading", message: "迟到的下载进度" });
    });
    expect(screen.getByText("更新已取消")).toBeTruthy();
    expect(polls).toBe(2);
  });

  it("在途更新的状态读取临时失败后继续轮询", async () => {
    vi.useFakeTimers();
    vi.mocked(invoke)
      .mockRejectedValueOnce(new Error("桥接暂时不可用"))
      .mockResolvedValueOnce({ phase: "cancelled", message: "更新已取消" });
    const { unmount } = render(
      <AppUpdateStatus
        initial={{ phase: "downloading", message: "正在下载新版" }}
      />,
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(screen.getByText("更新已取消")).toBeTruthy();
    expect(invoke).toHaveBeenCalledTimes(2);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("取消请求在卸载后返回时不回传新状态", async () => {
    let finish!: (value: AppInstallationStatus) => void;
    const onChange = vi.fn();
    vi.mocked(invoke).mockImplementation((action) =>
      action === "update_cancel"
        ? new Promise<AppInstallationStatus>((resolve) => {
            finish = resolve;
          })
        : Promise.resolve({ phase: "downloading", message: "正在下载新版" }),
    );
    const { unmount } = render(
      <AppUpdateStatus
        initial={{ phase: "downloading", message: "正在下载新版" }}
        onChange={onChange}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "取消更新" }));
    unmount();
    await act(async () => {
      finish({ phase: "cancelled", message: "更新已取消" });
    });
    expect(
      onChange.mock.calls.some(([value]) => value.phase === "cancelled"),
    ).toBe(false);
  });
});
