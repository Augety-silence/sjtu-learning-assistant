// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { AIExternalMCP } from "@/components/AIExternalMCP";
import { act, cleanup, fireEvent, render, screen } from "@/test/render";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({
  invoke,
  getKnowledgeMCPConfig: () => invoke("knowledge_mcp_config"),
}));
afterEach(() => {
  cleanup();
  invoke.mockReset();
});
it("知识库作为服务列表末项，配置使用独立只读入口而不自导入", async () => {
  invoke.mockImplementation(async (action: string) =>
    action === "ai_mcp_list"
      ? {
          items: [
            {
              id: "tavily",
              name: "Tavily",
              transport: "stdio",
              enabled: true,
              tools: [],
            },
          ],
        }
      : {
          command: "test-app",
          args: ["--knowledge-mcp-stdio"],
          read_only: true,
          transport: "stdio",
          tools: ["search_compiled_knowledge"],
        },
  );
  render(<AIExternalMCP />);
  await screen.findByText("Tavily");
  expect(
    document
      .querySelector(".extension-rows")
      ?.lastElementChild?.getAttribute("data-service-id"),
  ).toBe("sjtu-knowledge");
  expect(screen.queryByText("连接课程知识库")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "课程知识库服务配置" }));
  const input = await screen.findByRole("textbox", {
    name: "课程知识库 MCP 配置",
  });
  expect((input as HTMLTextAreaElement).value).toContain(
    "--knowledge-mcp-stdio",
  );
  expect(screen.getByLabelText("课程知识库只读工具").textContent).toContain(
    "search_compiled_knowledge",
  );
  expect(invoke.mock.calls.some((call) => call[0] === "ai_mcp_import")).toBe(
    false,
  );
});
it("非只读配置可见报错，不伪装为可连接的知识服务", async () => {
  invoke.mockImplementation(async (action: string) =>
    action === "ai_mcp_list"
      ? { items: [] }
      : {
          command: "test-app",
          args: ["--mcp-stdio"],
          read_only: false,
          tools: [],
        },
  );
  render(<AIExternalMCP />);
  fireEvent.click(screen.getByRole("button", { name: "课程知识库服务配置" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "只读配置无效",
  );
  expect(
    screen.queryByRole("textbox", { name: "课程知识库 MCP 配置" }),
  ).toBeNull();
});

it("知识库配置从加载切换为正文时保留固定外框及同一标题", async () => {
  let resolveConfig: (value: object) => void = () => undefined;
  const config = new Promise<object>((resolve) => {
    resolveConfig = resolve;
  });
  invoke.mockImplementation((action: string) =>
    action === "ai_mcp_list" ? Promise.resolve({ items: [] }) : config,
  );
  render(<AIExternalMCP />);
  const opener = screen.getByRole("button", { name: "课程知识库服务配置" });
  opener.focus();
  fireEvent.click(opener);
  expect(screen.getByRole("status").textContent).toBe("正在读取配置…");
  const title = screen.getByRole("heading", { name: "课程知识库 MCP" });
  const dialog = screen.getByRole("dialog", { name: "课程知识库 MCP" });
  const pendingFrame = dialog.parentElement?.dataset.stableFrame;
  await act(async () => {
    resolveConfig({
      command: "synthetic",
      args: ["--knowledge-mcp-stdio"],
      read_only: true,
      tools: ["search_compiled_knowledge"],
    });
  });
  expect(
    screen.getByRole("textbox", { name: "课程知识库 MCP 配置" }),
  ).toBeDefined();
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByRole("heading", { name: "课程知识库 MCP" })).toBe(title);
  expect([
    pendingFrame,
    screen.getByRole("dialog", { name: "课程知识库 MCP" }).parentElement
      ?.dataset.stableFrame,
  ]).toEqual(["true", "true"]);
  fireEvent.click(screen.getByRole("button", { name: "关闭配置窗口" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "课程知识库服务配置" }),
  );
});
