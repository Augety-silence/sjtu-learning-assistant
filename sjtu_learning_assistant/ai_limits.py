"""Shared request-size limits for AI chat validation and agent context assembly."""

MAX_CHAT_MESSAGES = 64
MAX_CHAT_MESSAGE_CHARS = 14_000
MAX_CHAT_CONTEXT_CHARS = 60_000
MAX_KNOWLEDGE_MESSAGE_CHARS = 160_000
MAX_KNOWLEDGE_CONTEXT_CHARS = 180_000
MAX_AGENT_CONTEXT_CHARS = 120_000
MAX_AGENT_TOOL_MESSAGE_CHARS = 24_000
AGENT_CONTEXT_CHAR_BUDGET = 108_000
SYSTEM_MESSAGE_CHAR_BUDGET = 13_500
MAX_SSE_RESPONSE_BYTES = 16 * 1024 * 1024
# 单次流式响应的总时长上限：4096 token 的长回答或推理模型在网关上可超过 2 分钟。
MAX_SSE_STREAM_SECONDS = 300.0
# 流式读超时（两次收到数据之间的最长间隔，含首包）。网关偶发“建立连接后不再返回任何数据”，
# 用较短的读超时尽快失败，由 Agent 在尚未输出任何内容时自动重试。
STREAM_IDLE_TIMEOUT_SECONDS = 60.0
# 单次模型请求的输出上限（DeepSeek 对话模型 8K）；更长的回答由 Agent 自动续写。
MAX_OUTPUT_TOKENS_PER_CALL = 8192
# 单次工具调用参数上限（写入文件内容经由工具参数传递）；更长的文件分多次 append。
MAX_TOOL_ARGUMENT_CHARS = 32_000
# 扩展后的综合助理同时包含学习、文件工作区和原生日历工具。
MAX_CHAT_TOOL_DEFINITIONS = 64

# 与流式/非流式校验及Agent出站装配共用，按ensure_ascii=False JSON字符计。
MAX_CHAT_TOOL_DEFINITION_CHARS = 32_000
