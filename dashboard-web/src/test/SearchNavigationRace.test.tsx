// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PreviewSearchToolbar } from "@/components/PreviewSearchToolbar";
import { RichPreviewContent } from "@/components/RichPreviewContent";

afterEach(cleanup);

describe("搜索导航请求边界", () => {
  it("Office/PDF 连续下一个使用数值回调逐项递增，不复用旧 active", () => {
    const onActive = vi.fn();
    render(
      <PreviewSearchToolbar
        query="资料"
        onQuery={() => {}}
        count={4}
        active={0}
        onActive={onActive}
      />,
    );
    const next = screen.getByRole("button", { name: "下一个匹配" });
    act(() => {
      fireEvent.click(next);
      fireEvent.click(next);
      fireEvent.click(next);
    });
    expect(onActive.mock.calls.map(([value]) => value)).toEqual([1, 2, 3]);
    fireEvent.click(screen.getByRole("button", { name: "上一个匹配" }));
    expect(onActive).toHaveBeenLastCalledWith(2);
    expect(
      onActive.mock.calls.every(([value]) => typeof value === "number"),
    ).toBe(true);
  });

  it("扫描中旧命中数量不允许按钮或Enter导航，并显示扫描反馈", () => {
    const onActive = vi.fn();
    const props = {
      query: "资料",
      onQuery: () => {},
      count: 3,
      active: 0,
      onActive,
    };
    const view = render(<PreviewSearchToolbar {...props} scanning />);
    expect(
      screen
        .getByRole("button", { name: "下一个匹配" })
        .hasAttribute("disabled"),
    ).toBe(true);
    expect(
      screen
        .getByRole("button", { name: "上一个匹配" })
        .hasAttribute("disabled"),
    ).toBe(true);
    expect(screen.getByRole("status").textContent).toContain("扫描");
    fireEvent.keyDown(screen.getByRole("searchbox"), { key: "Enter" });
    expect(onActive).not.toHaveBeenCalled();
    view.rerender(<PreviewSearchToolbar {...props} scanning={false} />);
    fireEvent.click(screen.getByRole("button", { name: "下一个匹配" }));
    expect(onActive).toHaveBeenLastCalledWith(1);
  });

  it("搜索词改变但父组件尚未回读时不导航旧命中", () => {
    const onActive = vi.fn();
    const onQuery = vi.fn();
    const props = { query: "资料", onQuery, count: 3, active: 0, onActive };
    const view = render(<PreviewSearchToolbar {...props} />);
    const input = screen.getByRole("searchbox");
    act(() => {
      fireEvent.change(input, { target: { value: "正文" } });
      fireEvent.keyDown(input, { key: "Enter" });
    });
    expect(onQuery).toHaveBeenCalledWith("正文");
    expect(onActive.mock.calls.map(([index]) => index)).toEqual([0]);
    expect(
      screen
        .getByRole("button", { name: "下一个匹配" })
        .hasAttribute("disabled"),
    ).toBe(true);
    expect(screen.getByRole("status").textContent).toContain("搜索");
    view.rerender(<PreviewSearchToolbar {...props} query="正文" count={2} />);
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onActive).toHaveBeenLastCalledWith(1);
  });

  it("普通文档输入的150ms等待期间关闭旧结果导航，完成后恢复", async () => {
    render(
      <RichPreviewContent kind="text" content="资料 资料 资料 正文 正文" />,
    );
    const input = screen.getByRole("searchbox");
    fireEvent.change(input, { target: { value: "资料" } });
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toBe("1 / 3"),
    );
    fireEvent.change(input, { target: { value: "正文" } });
    expect(
      screen
        .getByRole("button", { name: "下一个匹配" })
        .hasAttribute("disabled"),
    ).toBe(true);
    expect(screen.getByRole("status").textContent).toContain("搜索");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(
      document.querySelector('[data-search-current="true"]')?.textContent,
    ).toBe("资料");
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toBe("1 / 2"),
    );
    fireEvent.click(screen.getByRole("button", { name: "下一个匹配" }));
    expect(screen.getByRole("status").textContent).toBe("2 / 2");
  });

  it("普通文档快速连续点击仍准确前进，空搜索禁用导航", async () => {
    render(<RichPreviewContent kind="text" content="资料 资料 资料 资料" />);
    const input = screen.getByRole("searchbox");
    fireEvent.change(input, { target: { value: "资料" } });
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toBe("1 / 4"),
    );
    const next = screen.getByRole("button", { name: "下一个匹配" });
    act(() => {
      fireEvent.click(next);
      fireEvent.click(next);
    });
    expect(screen.getByRole("status").textContent).toBe("3 / 4");
    fireEvent.click(screen.getByRole("button", { name: "清除搜索" }));
    expect(
      screen
        .getByRole("button", { name: "下一个匹配" })
        .hasAttribute("disabled"),
    ).toBe(true);
  });
});
