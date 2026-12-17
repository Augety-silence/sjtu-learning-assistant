// @vitest-environment jsdom

import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { type ToastInput, ToastProvider, useToast } from "@/components/Toast";

function Trigger({ toast }: { toast: ToastInput }) {
  const { showToast } = useToast();
  return (
    <button type="button" onClick={() => showToast(toast)}>
      触发通知
    </button>
  );
}

function AutoToast({ toast }: { toast: ToastInput }) {
  const { showToast } = useToast();
  useEffect(() => {
    showToast(toast);
  }, [showToast, toast]);
  return null;
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("ToastProvider", () => {
  it("带操作的显式常驻提示保留刷新入口，替换后恢复有界计时", () => {
    vi.useFakeTimers();
    const refresh = vi.fn();
    const result = render(
      <ToastProvider>
        <Trigger
          toast={{
            id: "sync",
            kind: "success",
            message: "保留草稿",
            persistent: true,
            action: { label: "刷新当前页", onClick: refresh },
          }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    act(() => vi.advanceTimersByTime(60_000));
    expect(screen.getByRole("button", { name: "刷新当前页" })).toBeTruthy();
    result.rerender(
      <ToastProvider>
        <Trigger toast={{ id: "sync", kind: "info", message: "重新同步" }} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    act(() => vi.advanceTimersByTime(4500));
    expect(screen.queryByRole("status")).toBeNull();
    expect(refresh).not.toHaveBeenCalled();
  });

  it("没有操作入口的 persistent 参数不能产生无期限通知", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger
          toast={{ kind: "info", message: "普通提示", persistent: true }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    act(() => vi.advanceTimersByTime(4500));
    expect(screen.queryByRole("status")).toBeNull();
  });
  it("同一条通知的重试在快速双击和退场期间只执行一次", () => {
    vi.useFakeTimers();
    const retry = vi.fn();
    render(
      <ToastProvider>
        <Trigger
          toast={{
            kind: "error",
            message: "同步失败",
            action: { label: "重试", onClick: retry },
          }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    const retryButton = screen.getByRole("button", { name: "重试" });
    act(() => {
      fireEvent.click(retryButton);
      fireEvent.click(retryButton);
    });
    fireEvent.click(retryButton);
    expect(retry).toHaveBeenCalledOnce();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("相同 id 更新后的新通知仍可执行一次重试", () => {
    vi.useFakeTimers();
    const retry = vi.fn();
    render(
      <ToastProvider>
        <Trigger
          toast={{
            id: "retry-job",
            kind: "error",
            message: "同步失败",
            action: { label: "重试", onClick: retry },
          }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(retry).toHaveBeenCalledTimes(2);
  });

  it("长通知正文可用键盘聚焦阅读，失焦后自然关闭", () => {
    vi.useFakeTimers();
    const message = "本机同步结果与重试说明。".repeat(100);
    render(
      <ToastProvider>
        <Trigger toast={{ kind: "info", message, duration: 1000 }} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    const content = screen.getByRole("status").querySelector("p");
    expect(content?.tabIndex).toBe(0);
    expect(content?.textContent).toBe(message);
    act(() => content?.focus());
    expect(document.activeElement).toBe(content);
    act(() => vi.advanceTimersByTime(30_000));
    expect(screen.getByRole("status")).toBeTruthy();
    act(() => screen.getByRole("button", { name: "触发通知" }).focus());
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.queryByRole("status")).toBeNull();
    expect(content?.tabIndex).toBe(-1);
  });

  it("错误通知会自然关闭，并支持可执行 action", () => {
    vi.useFakeTimers();
    const retry = vi.fn();
    render(
      <ToastProvider>
        <Trigger
          toast={{
            kind: "error",
            message: "同步失败",
            action: { label: "重试", onClick: retry },
          }}
        />
      </ToastProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    expect(screen.getByRole("alert").textContent).toContain("同步失败");
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(retry).toHaveBeenCalledOnce();
    expect(screen.queryByRole("alert")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    act(() => vi.advanceTimersByTime(6499));
    expect(screen.getByRole("alert")).toBeTruthy();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("同 id 更新会替换内容和 timer，不会产生重复通知", () => {
    vi.useFakeTimers();
    function UpdateToast() {
      const { showToast } = useToast();
      return (
        <button
          type="button"
          onClick={() => {
            showToast({
              id: "job",
              kind: "info",
              message: "处理中",
              duration: 500,
            });
            showToast({
              id: "job",
              kind: "success",
              message: "已完成",
              duration: 1000,
            });
          }}
        >
          更新
        </button>
      );
    }
    render(
      <ToastProvider>
        <UpdateToast />
      </ToastProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "更新" }));
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(screen.getByRole("status").textContent).toContain("已完成");
    act(() => vi.advanceTimersByTime(500));
    expect(screen.getByRole("status")).toBeTruthy();
    act(() => vi.advanceTimersByTime(500));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("鼠标悬停时暂停倒计时，移开后从剩余时间继续", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger
          toast={{ kind: "info", message: "可暂停通知", duration: 1000 }}
        />
      </ToastProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    const toast = screen.getByRole("status");
    expect(toast.querySelector(".toast-progress")).toBeTruthy();
    act(() => vi.advanceTimersByTime(600));
    fireEvent.mouseEnter(toast);
    act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByRole("status")).toBeTruthy();
    fireEvent.mouseLeave(toast);
    act(() => vi.advanceTimersByTime(399));
    expect(screen.getByRole("status")).toBeTruthy();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it.each(["success", "error", "info"] as const)(
    "%s 显式零时长仍在有限时间内自然关闭",
    (kind) => {
      vi.useFakeTimers();
      render(
        <ToastProvider>
          <Trigger toast={{ kind, message: "短通知", duration: 0 }} />
        </ToastProvider>,
      );
      fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
      const role = kind === "error" ? "alert" : "status";
      expect(screen.getByRole(role)).toBeTruthy();
      act(() => vi.advanceTimersByTime(kind === "error" ? 6500 : 4500));
      expect(screen.queryByRole(role)).toBeNull();
    },
  );

  it.each([-1, Number.NaN, Number.POSITIVE_INFINITY])(
    "非法时长 %s 回落到有界错误通知时长",
    (duration) => {
      vi.useFakeTimers();
      render(
        <ToastProvider>
          <Trigger toast={{ kind: "error", message: "连接失败", duration }} />
        </ToastProvider>,
      );
      fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
      act(() => vi.advanceTimersByTime(6499));
      expect(screen.getByRole("alert")).toBeTruthy();
      act(() => vi.advanceTimersByTime(1));
      expect(screen.queryByRole("alert")).toBeNull();
    },
  );

  it("过长通知最多展示十五秒", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger
          toast={{ kind: "info", message: "长通知", duration: 60_000 }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    act(() => vi.advanceTimersByTime(14_999));
    expect(screen.getByRole("status")).toBeTruthy();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("突发通知最多保留四条并清理移出的倒计时", () => {
    vi.useFakeTimers();
    function BurstToast() {
      const { showToast } = useToast();
      return (
        <button
          type="button"
          onClick={() => {
            for (let index = 0; index < 8; index += 1)
              showToast({
                id: `burst-${index}`,
                kind: "info",
                message: `通知 ${index}`,
                duration: 1000,
              });
          }}
        >
          批量通知
        </button>
      );
    }
    render(
      <ToastProvider>
        <BurstToast />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "批量通知" }));
    expect(screen.getAllByRole("status")).toHaveLength(4);
    expect(
      screen.getAllByRole("status").map((toast) => toast.textContent),
    ).toEqual([4, 5, 6, 7].map((index) => `通知 ${index}`));
    expect(vi.getTimerCount()).toBe(4);
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("偶然鼠标长期停驻只提供五秒阅读宽限而不永久悬停", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger
          toast={{ kind: "info", message: "可暂停通知", duration: 1000 }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    fireEvent.mouseEnter(screen.getByRole("status"));
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByRole("status")).toBeTruthy();
    act(() => vi.advanceTimersByTime(999));
    expect(screen.getByRole("status")).toBeTruthy();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("反复进入鼠标区域不会重置已消耗的阅读宽限", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger
          toast={{ kind: "info", message: "阅读宽限", duration: 1000 }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    const toast = screen.getByRole("status");
    fireEvent.mouseEnter(toast);
    act(() => vi.advanceTimersByTime(3000));
    fireEvent.mouseLeave(toast);
    act(() => vi.advanceTimersByTime(100));
    fireEvent.mouseEnter(toast);
    act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByRole("status")).toBeTruthy();
    act(() => vi.advanceTimersByTime(900));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("键盘主动聚焦保留操作机会，失焦后从剩余时间关闭", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger
          toast={{ kind: "error", message: "读取失败", duration: 1000 }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    const close = screen.getByRole("button", { name: "关闭通知" });
    fireEvent.focus(close);
    act(() => vi.advanceTimersByTime(60_000));
    expect(screen.getByRole("alert")).toBeTruthy();
    fireEvent.blur(close, {
      relatedTarget: screen.getByRole("button", { name: "触发通知" }),
    });
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("同 id 再次提示会重启可见进度并保留新的完整阅读时间", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger
          toast={{
            id: "refresh",
            kind: "success",
            message: "已更新",
            duration: 1000,
          }}
        />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    const previousProgress = screen
      .getByRole("status")
      .querySelector(".toast-progress");
    act(() => vi.advanceTimersByTime(600));
    fireEvent.click(screen.getByRole("button", { name: "触发通知" }));
    expect(
      screen.getByRole("status").querySelector(".toast-progress"),
    ).not.toBe(previousProgress);
    act(() => vi.advanceTimersByTime(999));
    expect(screen.getByRole("status")).toBeTruthy();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("突发通知优先淘汰未聚焦条目并保留键盘当前操作", () => {
    vi.useFakeTimers();
    const scheduleSpy = vi.spyOn(window, "setTimeout");
    const clearSpy = vi.spyOn(window, "clearTimeout");
    function BackgroundNotifications() {
      const { showToast } = useToast();
      return (
        <>
          <button
            type="button"
            onClick={() =>
              showToast({
                id: "focused-toast",
                kind: "error",
                message: "当前键盘操作",
                duration: 1000,
              })
            }
          >
            开始操作
          </button>
          <button
            type="button"
            onClick={() => {
              for (let index = 0; index < 4; index += 1)
                showToast({
                  id: `background-${index}`,
                  kind: "info",
                  message: `后台通知 ${index}`,
                  duration: 1000,
                });
            }}
          >
            模拟后台到达
          </button>
        </>
      );
    }
    render(
      <ToastProvider>
        <BackgroundNotifications />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "开始操作" }));
    const close = screen.getByRole("button", { name: "关闭通知" });
    act(() => close.focus());
    expect(document.activeElement).toBe(close);
    fireEvent.click(screen.getByRole("button", { name: "模拟后台到达" }));
    expect(screen.getByRole("alert").textContent).toContain("当前键盘操作");
    expect(screen.getAllByRole("status")).toHaveLength(3);
    expect(
      screen.getAllByRole("status").map((toast) => toast.textContent),
    ).toEqual([1, 2, 3].map((index) => `后台通知 ${index}`));
    expect(document.activeElement).toBe(close);
    // Real focus also schedules JSDOM's selectionchange timer (0ms).
    // Inspect notification lifetime handles instead of counting unrelated timers.
    const lifetimeHandles = scheduleSpy.mock.calls.flatMap(
      ([, delay], index) =>
        delay === 1000 ? [scheduleSpy.mock.results[index].value] : [],
    );
    expect(lifetimeHandles).toHaveLength(5);
    expect(clearSpy).toHaveBeenCalledWith(lifetimeHandles[0]);
    expect(clearSpy).toHaveBeenCalledWith(lifetimeHandles[1]);
    act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
    act(() => screen.getByRole("button", { name: "开始操作" }).focus());
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("卸载 Provider 时清理未完成 timer", () => {
    vi.useFakeTimers();
    const clearTimeoutSpy = vi.spyOn(window, "clearTimeout");
    const toast = {
      kind: "info",
      message: "稍后关闭",
      duration: 5000,
    } as const;
    const { unmount } = render(
      <ToastProvider>
        <AutoToast toast={toast} />
      </ToastProvider>,
    );

    expect(vi.getTimerCount()).toBe(1);
    unmount();
    expect(clearTimeoutSpy).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });
});
