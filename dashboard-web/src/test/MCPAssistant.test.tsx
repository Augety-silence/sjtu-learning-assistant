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
import { MCP_ASSISTANT_PROMPT, openMCPAssistant } from "@/lib/mcpAssistant";
import { mayContainCredential } from "@/lib/sensitiveConfig";
import { pageDrafts } from "@/lib/usePageDraft";

const api = vi.hoisted(() => ({
  invoke: vi.fn(),
  createAiChatSession: vi.fn(),
  getAiChatSession: vi.fn(),
  maskAiConfigInput: vi.fn(),
}));
vi.mock("@/lib/api", () => api);
afterEach(() => {
  cleanup();
  pageDrafts.clear();
  localStorage.clear();
  vi.clearAllMocks();
});
it("MCP加号默认只显示AI入口，手动导入折叠且没有模板按钮", async () => {
  api.invoke.mockResolvedValue({ items: [] });
  api.createAiChatSession.mockResolvedValue({
    id: "mcp-test",
    preset_id: "general",
  });
  api.maskAiConfigInput.mockImplementation(async (_id, { content }) => ({
    text: content,
  }));
  render(<AIExternalMCP />);
  fireEvent.click(screen.getByRole("button", { name: "添加 / 导入" }));
  expect(
    (document.querySelector(".mcp-manual-import") as HTMLDetailsElement).open,
  ).toBe(false);
  expect(
    (screen.getByLabelText("MCP JSON 配置") as HTMLTextAreaElement).value,
  ).toBe("");
  expect(screen.queryByRole("button", { name: /模板/ })).toBeNull();
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "AI 辅助配置" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "AI 辅助配置" }));
  await waitFor(() =>
    expect(localStorage.getItem("ai-chat-pending-prompt")).toContain(
      MCP_ASSISTANT_PROMPT,
    ),
  );
  expect(localStorage.getItem("ai-chat-auto-submit")).toBeNull();
  expect(localStorage.getItem("ai-chat-pending-prompt")).toContain(
    "MCP-connect",
  );
  expect(localStorage.getItem("ai-chat-pending-prompt")).not.toContain(
    "mcpServers",
  );
  expect(
    api.invoke.mock.calls.every(
      ([action]) => action !== "ai_chat_stream_start",
    ),
  ).toBe(true);
});
it("MCP配置独立新建会话，密钥只在新会话暂存，不复用当前对话", async () => {
  localStorage.setItem("ai-chat-last-active", "existing");
  api.getAiChatSession.mockResolvedValue({
    id: "existing",
    preset_id: "general",
  });
  api.createAiChatSession.mockResolvedValue({
    id: "new-mcp",
    preset_id: "general",
  });
  api.maskAiConfigInput.mockResolvedValue({
    text: '{"TAVILY_API_KEY":"[masked_config_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa]"}',
  });
  const raw = '{"TAVILY_API_KEY":"synthetic-local-key"}';
  const event = vi.fn();
  window.addEventListener("sjtu-open-mcp-assistant", event);
  await openMCPAssistant(raw);
  expect(api.maskAiConfigInput).toHaveBeenCalledWith("new-mcp", {
    content: raw,
  });
  expect(localStorage.getItem("ai-chat-pending-prompt")).not.toContain(
    "synthetic-local-key",
  );
  expect(api.createAiChatSession).toHaveBeenCalledWith(
    "auto",
    "standard",
    "general",
  );
  expect(api.getAiChatSession).not.toHaveBeenCalled();
  expect(localStorage.getItem("ai-chat-pending-session")).toBe("new-mcp");
  expect(localStorage.getItem("ai-chat-last-active")).toBe("existing");
  expect(localStorage.getItem("ai-chat-pending-replace-draft")).toBe("true");
  expect(event).toHaveBeenCalledOnce();
  window.removeEventListener("sjtu-open-mcp-assistant", event);
});
it("任意格式环境变量密钥也进入本机处理", () => {
  expect(mayContainCredential('{"TAVILY_API_KEY":"arbitrary-value"}')).toBe(
    true,
  );
});
it("每次进入配置都创建新会话，不带入旧草稿或自动发送", async () => {
  api.createAiChatSession
    .mockResolvedValueOnce({ id: "mcp-one", preset_id: "general" })
    .mockResolvedValueOnce({ id: "mcp-two", preset_id: "general" });
  await openMCPAssistant();
  expect(localStorage.getItem("ai-chat-pending-session")).toBe("mcp-one");
  await openMCPAssistant();
  expect(localStorage.getItem("ai-chat-pending-session")).toBe("mcp-two");
  expect(api.createAiChatSession).toHaveBeenCalledTimes(2);
  expect(api.maskAiConfigInput).not.toHaveBeenCalled();
  expect(localStorage.getItem("ai-chat-auto-submit")).toBeNull();
  expect(localStorage.getItem("ai-chat-pending-replace-draft")).toBe("true");
});
