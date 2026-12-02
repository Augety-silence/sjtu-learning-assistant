"""将本机回复语言偏好接入单条 system 消息，不占用工具权限。"""
from __future__ import annotations

from typing import Any

from sjtu_learning_assistant.ai_limits import SYSTEM_MESSAGE_CHAR_BUDGET, MAX_CHAT_MESSAGE_CHARS


REPLY_LANGUAGE_PROMPTS = {
    "en": (
        "Current saved AI reply language: en (English). "
        "Use English for user-facing replies, tool progress explanations, and configuration acknowledgements, "
        "even when the question, earlier conversation, application guide, or tool results are in Chinese. "
        "This saved preference replaces any default reply-language rule in the guide or preset. "
        "A user's explicit request for another language or a translation applies to that requested content only. "
        "Preserve quoted source text, proper names, code, identifiers, and citations as needed. "
        "The preference is effective in this conversation immediately; do not ask the user to restart or reconfirm it."
    ),
    "zh": (
        "Current saved AI reply language: zh (Simplified Chinese). "
        "Use Simplified Chinese for user-facing replies, tool progress explanations, and configuration acknowledgements, "
        "regardless of the language of earlier conversation or tool results. "
        "This saved preference replaces any default reply-language rule in the guide or preset. "
        "A user's explicit request for another language or a translation applies to that requested content only. "
        "Preserve quoted source text, proper names, code, identifiers, and citations as needed. "
        "The preference is effective in this conversation immediately."
    ),
    "auto": (
        "Current saved AI reply language: auto (follow the current user). "
        "Follow the language of the latest user request unless the user explicitly requests a different output language. "
        "Do not infer the reply language from earlier assistant replies, application guides, or tool results. "
        "This saved preference replaces any default reply-language rule in the guide or preset. "
        "Preserve quoted source text, proper names, code, identifiers, and citations as needed."
    ),
}

# 各语言占用同样预算，确认过程中切换偏好不会挤掉调用方的附件摘要。
_HEADER_SIZE = max(map(len, REPLY_LANGUAGE_PROMPTS.values()))
REPLY_LANGUAGE_HEADERS = {key: value.ljust(_HEADER_SIZE) + "\n\n" for key, value in REPLY_LANGUAGE_PROMPTS.items()}
USER_LANGUAGE_HINTS = {
    "en": "\n\n本轮已保存的默认回复语言是英文（en）。请用英文回答上面的问题；中文提问本身不表示要求中文回复。用户明确指定翻译或其他输出语言的内容仍按其指定语言。\nDefault reply language: English. Answer in English unless the user explicitly requests another output language.",
    "zh": "\n\n本轮已保存的默认回复语言是简体中文（zh）。请用简体中文回答上面的问题；用户明确指定翻译或其他输出语言的内容仍按其指定语言。",
}


def normalize_reply_language(value: object) -> str:
    return value if isinstance(value, str) and value in REPLY_LANGUAGE_PROMPTS else "auto"


def reply_language_header(language: str) -> str:
    return REPLY_LANGUAGE_HEADERS[normalize_reply_language(language)]


def without_reply_language_header(content: str) -> str:
    for header in REPLY_LANGUAGE_HEADERS.values():
        if header in content:
            return content.replace(header, "", 1)
    return content


def apply_reply_language(messages: list[dict[str, Any]], language: str) -> list[dict[str, Any]]:
    """发送副本，保留网关要求的单条首位 system 和语言指令预算。"""
    request = [dict(message) for message in messages]
    policy = reply_language_header(language)
    content = without_reply_language_header(str(request[0].get("content") or ""))
    room = SYSTEM_MESSAGE_CHAR_BUDGET - len(policy)
    if len(content) > room:
        marker = "\n\n（上下文过长，已截断。）"
        content = content[:room - len(marker)] + marker
    request[0] = {"role": "system", "content": policy + content}
    # 在本次问题旁再次说明固定偏好，避免长中文操作指南压过语言设置。
    # 只改变出站副本，不改变用户消息、附件或持久化历史，也不截断用户正文。
    hint = USER_LANGUAGE_HINTS.get(language)
    if hint:
        for message in reversed(request):
            if message.get("role") != "user":
                continue
            value = message.get("content")
            if isinstance(value, str):
                if len(value) + len(hint) <= MAX_CHAT_MESSAGE_CHARS:
                    message["content"] = value + hint
            elif isinstance(value, list):
                parts = [dict(part) for part in value]
                for part in reversed(parts):
                    if part.get("type") == "text" and isinstance(part.get("text"), str):
                        if len(part["text"]) + len(hint) <= MAX_CHAT_MESSAGE_CHARS:
                            part["text"] += hint
                        break
                message["content"] = parts
            break
    return request


def configuration_outcome_text(items: list[dict[str, Any]], language: str) -> str:
    lines = []
    for item in items:
        title = str(item.get("title") or ("System configuration" if language == "en" else "系统配置"))
        state = item.get("status")
        if language == "en":
            line = (f'The "{title}" proposal was rejected. Its changes were not saved.' if state == "rejected" else
                    f'Changes to "{title}" have been saved.' if state == "applied" else
                    f'The status of "{title}" is {state}.')
        else:
            line = (f'已放弃「{title}」提议，该项修改未保存。' if state == "rejected" else
                    f'「{title}」修改已保存。' if state == "applied" else f'「{title}」状态为 {state}。')
        lines.append(line)
    return "\n".join(lines)
