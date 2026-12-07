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
