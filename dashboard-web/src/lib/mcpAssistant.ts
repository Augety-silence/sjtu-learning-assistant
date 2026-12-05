import { createAiChatSession, maskAiConfigInput } from "@/lib/api";

export const MCP_ASSISTANT_PROMPT =
  "请使用内置 MCP-connect 技能，在本应用完成我指定的 MCP 服务配置。先读取当前配置，复用已有服务；根据我补充的服务名称、标准 JSON、官方文档或连接地址，选择本地 stdio、HTTP 或 SSE 接入方式。提供 ZIP 时实际下载、检查并安装或解压，在本机绑定环境变量；需要登录获取 key 时提供官方教程链接和获取步骤。按需读取技能的参考示例并使用配置检查脚本，绑定本机保存的凭据，实际保存配置并验证连接与可用工具；条件具备时做一次最小只读业务验证。保留其他服务和权限。只保存模板或尚缺凭据、用户授权、工具权限时，明确当前状态和缺少的具体项目，不声称已经可用。";

export async function openMCPAssistant(config = "") {
  const session = await createAiChatSession("auto", "standard", "general");
  // 原始JSON只交给本机入口，持久重试记录与模型上下文使用本机引用。
  const masked = config.trim()
    ? await maskAiConfigInput(session.id, { content: config })
    : { text: "" };
  window.localStorage.setItem("ai-chat-pending-session", session.id);
  window.localStorage.setItem("ai-chat-pending-replace-draft", "true");
  window.localStorage.setItem(
    "ai-chat-pending-prompt",
    `${MCP_ASSISTANT_PROMPT}${masked.text ? `\n\n参考配置：\n${masked.text}` : ""}\n\n补充信息：`,
  );
  window.localStorage.removeItem("ai-chat-auto-submit");
  window.localStorage.removeItem("ai-chat-new-session");
  window.localStorage.removeItem("ai-chat-pending-context");
  window.dispatchEvent(
    new CustomEvent("sjtu-open-mcp-assistant", { detail: { session } }),
  );
}
