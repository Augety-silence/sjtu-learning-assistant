// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GallerySearch } from "@/ui/product/GallerySearch";
import { filterGalleryScenes } from "@/ui/product/gallerySearchModel";
import type { GalleryScene } from "@/ui/product/productGalleryScenes";

const scenes: GalleryScene[] = [
  {
    id: "a",
    name: "课程消息",
    category: "完整产品",
    path: "messages.html",
    description: "搜索消息",
    content: "阅读课程安排",
    steps: [],
  },
  {
    id: "b",
    name: "课程资料",
    category: "完整产品",
    path: "materials.html",
    description: "预览课件",
    steps: [{ kind: "input", label: "输入课程关键词", value: "文本分类" }],
  },
  {
    id: "c",
    name: "MCP 服务",
    category: "专项仿真",
    path: "mcp.html",
    description: "连接与重试",
    steps: [],
  },
];
afterEach(cleanup);

function setup(query = "课程", selectedId = "c") {
  const onSelect = vi.fn();
  const onQueryChange = vi.fn();
  const props = { scenes, query, selectedId, onSelect, onQueryChange };
  const view = render(<GallerySearch {...props} />);
  return { ...view, props, onSelect, onQueryChange };
}

describe("GallerySearch", () => {
  it("过滤忽略大小写和首尾空白，覆盖实际内容及操作文本", () => {
    expect(filterGalleryScenes(scenes, "  mCp ")).toEqual([scenes[2]]);
    expect(filterGalleryScenes(scenes, "文本分类")).toEqual([scenes[1]]);
    expect(filterGalleryScenes(scenes, "课程")).toEqual(scenes.slice(0, 2));
    expect(filterGalleryScenes(scenes, " ")).toEqual(scenes);
  });

  it("下一个和上一个真正选择匹配入口并循环显示当前位置", () => {
    const { onSelect } = setup();
    expect(screen.getByRole("status").textContent).toContain("2 个匹配");
    fireEvent.click(screen.getByRole("button", { name: "下一个" }));
    expect(onSelect).toHaveBeenLastCalledWith("a");
    expect(screen.getByRole("status").textContent).toContain("1 / 2");
    fireEvent.click(screen.getByRole("button", { name: "下一个" }));
    expect(onSelect).toHaveBeenLastCalledWith("b");
    expect(screen.getByRole("status").textContent).toContain("2 / 2");
    fireEvent.click(screen.getByRole("button", { name: "下一个" }));
    expect(onSelect).toHaveBeenLastCalledWith("a");
    fireEvent.click(screen.getByRole("button", { name: "上一个" }));
    expect(onSelect).toHaveBeenLastCalledWith("b");
    expect(screen.getByRole("status").querySelector("mark")?.textContent).toBe(
      "课程",
    );
  });

  it("同批连续点击不依赖迟到的 selectedId，每次前进一项", () => {
    const { onSelect } = setup();
    const next = screen.getByRole("button", { name: "下一个" });
    act(() => {
      fireEvent.click(next);
      fireEvent.click(next);
      fireEvent.click(next);
    });
    expect(onSelect.mock.calls.map(([id]) => id)).toEqual(["a", "b", "a"]);
  });

  it("查询变化会清空旧定位，只从新匹配结果开始", () => {
    const { onSelect, onQueryChange, rerender, props } = setup();
    fireEvent.click(screen.getByRole("button", { name: "下一个" }));
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "MCP" },
    });
    expect(onQueryChange).toHaveBeenCalledWith("MCP");
    rerender(<GallerySearch {...props} query="MCP" />);
    expect(screen.getByRole("status").textContent).toContain("1 个匹配");
    expect(screen.getByRole("status").textContent).not.toContain("课程消息");
    fireEvent.click(screen.getByRole("button", { name: "下一个" }));
    expect(onSelect).toHaveBeenLastCalledWith("c");
    expect(screen.getByRole("status").textContent).toContain("1 / 1");
  });

  it.each(["", "   ", "没有这个页面"])(
    "空词或无匹配 %s 禁用定位并明确反馈",
    (query) => {
      const { onSelect } = setup(query);
      expect(
        screen.getByRole("button", { name: "下一个" }).hasAttribute("disabled"),
      ).toBe(true);
      expect(
        screen.getByRole("button", { name: "上一个" }).hasAttribute("disabled"),
      ).toBe(true);
      fireEvent.keyDown(screen.getByRole("searchbox"), { key: "Enter" });
      expect(onSelect).not.toHaveBeenCalled();
      expect(screen.getByRole("status").textContent).toContain(
        query.trim() ? "没有匹配" : "输入关键词",
      );
    },
  );

  it("Enter 前进，Shift+Enter 后退，输入法组词不触发跳转", () => {
    const { onSelect } = setup();
    const input = screen.getByRole("searchbox");
    fireEvent.keyDown(input, { key: "Enter", isComposing: true });
    expect(onSelect).not.toHaveBeenCalled();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSelect).toHaveBeenLastCalledWith("a");
    fireEvent.keyDown(input, { key: "Enter", shiftKey: true });
    expect(onSelect).toHaveBeenLastCalledWith("b");
  });

  it("目录手动选择会同步当前匹配位置，继续定位不跳回旧项", () => {
    const { onSelect, rerender, props } = setup();
    fireEvent.click(screen.getByRole("button", { name: "下一个" }));
    rerender(<GallerySearch {...props} selectedId="b" />);
    expect(screen.getByRole("status").textContent).toContain("2 / 2");
    fireEvent.click(screen.getByRole("button", { name: "下一个" }));
    expect(onSelect).toHaveBeenLastCalledWith("a");
  });
});
