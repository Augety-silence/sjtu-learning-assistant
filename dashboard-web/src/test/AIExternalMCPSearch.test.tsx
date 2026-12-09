// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AIExternalMCP } from "@/components/AIExternalMCP";
import { pageDrafts } from "@/lib/usePageDraft";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
afterEach(() => {
  cleanup();
  pageDrafts.clear();
  invoke.mockReset();
});

it.each(["search", "tavily_search", "tavily-search"])(
  "%s 工具可从服务配置提交搜索并展示结果",
  async (tool) => {
    invoke.mockImplementation(async (action) =>
      action === "ai_mcp_test"
        ? { text: "合成搜索结果", isError: false }
        : {
            items: [
              {
                id: "synthetic",
                name: "合成服务",
                enabled: true,
                permission: "read_only",
                transport: "stdio",
                command: "synthetic",
                env_keys: [],
                tools: [
                  {
                    name: tool,
                    enabled: true,
                    read_only: true,
                    description: "搜索",
                  },
                ],
              },
            ],
          },
    );
    render(<AIExternalMCP />);
    const service = await screen.findByRole("button", { name: /合成服务/ });
    await waitFor(() =>
      expect(
        (
          screen.getByRole("switch", {
            name: "启用 MCP 合成服务",
          }) as HTMLInputElement
        ).disabled,
      ).toBe(false),
    );
    fireEvent.click(service);
    fireEvent.change(screen.getByLabelText("MCP 测试搜索词"), {
      target: { value: "合成查询" },
    });
    fireEvent.click(screen.getByRole("button", { name: "测试搜索" }));
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("ai_mcp_test", {
        id: "synthetic",
        query: "合成查询",
      }),
    );
    expect((await screen.findByLabelText("MCP 搜索结果")).textContent).toBe(
      "合成搜索结果",
    );
  },
);

it("添加 MCP 的手动 JSON 区域展开时保留固定外框且不执行导入", async () => {
  invoke.mockResolvedValue({ items: [] });
  render(<AIExternalMCP />);
  await screen.findByRole("button", { name: "添加服务" });
  fireEvent.click(screen.getByRole("button", { name: "添加 / 导入" }));
  const dialog = screen.getByRole("dialog", { name: "添加 MCP 服务" });
  const title = screen.getByRole("heading", { name: "添加 MCP 服务" });
  const collapsedFrame = dialog.parentElement?.dataset.stableFrame;
  const details = screen.getByText("手动导入 JSON").closest("details");
  expect(details).not.toBeNull();
  const manual = details as HTMLDetailsElement;
  expect(manual.open).toBe(false);
  // jsdom 不实现 summary 的原生展开行为，显式派发浏览器 toggle 事件。
  manual.open = true;
  fireEvent(manual, new Event("toggle"));
  await waitFor(() => expect(manual.open).toBe(true));
  fireEvent.change(screen.getByRole("textbox", { name: "MCP JSON 配置" }), {
    target: { value: '{"mcpServers":{}}' },
  });
  expect(screen.getByRole("heading", { name: "添加 MCP 服务" })).toBe(title);
  expect([
    collapsedFrame,
    screen.getByRole("dialog", { name: "添加 MCP 服务" }).parentElement?.dataset
      .stableFrame,
  ]).toEqual(["true", "true"]);
  expect(invoke.mock.calls.some((call) => call[0] === "ai_mcp_import")).toBe(
    false,
  );
  fireEvent.click(screen.getByRole("button", { name: "关闭配置窗口" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});
