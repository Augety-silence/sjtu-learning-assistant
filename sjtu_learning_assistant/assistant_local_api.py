"""本机普通会话入口；只转发桌面桥，不补业务目标或改变授权。"""
from __future__ import annotations

import json

from .campus_web import CampusWebError


OPERATIONS = {
    "assistant_chat_session": "ai_chat_session",
    "assistant_chat_stream_start": "ai_chat_stream_start",
    "assistant_chat_steer": "ai_chat_steer",
    "assistant_task_status": "ai_task_status",
}
_FIELDS = {
    "assistant_chat_session": {"session_id", "before_message_id", "limit"},
    "assistant_chat_stream_start": {
        "session_id", "content", "model", "thinking_depth", "preset_id",
        "attachment_ids", "page_context", "skill_ids",
    },
    "assistant_chat_steer": {
        "session_id", "task_id", "content", "request_id", "attachment_ids",
    },
    "assistant_task_status": {"task_id", "after_sequence"},
}

_SESSION_BYTES = 200_000
_MESSAGE_BYTES = 100_000
_RECORD_BYTES = 48_000


def _size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _local_record(value, *, message=False):
    """只缩小本次读取 DTO；大字段省略可见，持久记录与任务状态不变。"""
    row = dict(value)
    omitted = []
    if message and row.get("trace_id") and row.get("tool_runs"):
        row.pop("tool_runs")
        row["tool_runs_trace_id"] = row["trace_id"]
        omitted.append("tool_runs")
    if _size(row) > _RECORD_BYTES:
        for field in (("reasoning_content", "attachments", "tool_runs") if message
                      else ("steps", "tool_runs")):
            if field in row:
                if field == "tool_runs" and isinstance(row[field], list):
                    row["tool_run_count"] = len(row[field])
                row.pop(field)
                omitted.append(field)
            if _size(row) <= _RECORD_BYTES:
                break
        if _size(row) > _RECORD_BYTES and isinstance(row.get("content"), str):
            row["content_original_chars"] = len(row["content"])
            row["content"] = row["content"][:8_000]
            row["content_truncated"] = True
        if _size(row) > _RECORD_BYTES:
            keep = {"id", "role", "trace_id", "created_at", "status", "preset_id", "content",
                    "content_original_chars", "content_truncated", "tool_run_count"}
            omitted.extend(key for key in row if key not in keep)
            row = {key: (item[:256] if isinstance(item, str) and key != "content" else item)
                   for key, item in row.items() if key in keep}
    if omitted:
        row["local_view_omitted_fields"] = list(dict.fromkeys(omitted))
    return row


def _session_window(session, arguments):
    """默认保留小会话原格式；长会话按稳定消息 ID 返回最新完整对话轮。"""
    if not ({"limit", "before_message_id"} & arguments.keys()) and _size(session) <= _SESSION_BYTES:
        return session
    messages = session.get("messages", [])
    traces = session.get("traces", [])
    receipts = session.get("operation_receipts", [])
    if any(not isinstance(rows, list) or any(type(row) is not dict for row in rows)
           for rows in (messages, traces, receipts)):
        raise CampusWebError("桌面会话历史格式无效。", category="protocol")
    end = len(messages)
    cursor = arguments.get("before_message_id")
    if cursor is not None:
        matches = [index for index, row in enumerate(messages) if str(row.get("id")) == cursor]
        if len(matches) != 1:
            raise CampusWebError("会话历史分页消息不存在。", category="invalid_params")
        end = matches[0]
    start = max(0, end - arguments.get("limit", 40))
    # 分页边界落在助手回复上时，同时保留其紧邻的用户消息。
    if start and messages[start].get("role") == "assistant" and messages[start - 1].get("role") == "user":
        start -= 1
    view = {key: value for key, value in session.items()
            if key not in {"messages", "traces", "operation_receipts"}}
    window = dict(messages_total=len(messages), matching_messages=end,
                  messages_returned=0, has_older=False, next_before_message_id=None,
                  traces_total=len(traces), traces_returned=0,
                  operation_receipts_total=len(receipts), operation_receipts_returned=0,
                  truncated=True)
    view.update(messages=[], traces=[], operation_receipts=[], history_window=window)
    groups = []
    for row in messages[start:end]:
        if not groups or row.get("role") == "user":
            groups.append([])
        groups[-1].append(_local_record(row, message=True))
    for group in reversed(groups):
        candidate = group + view["messages"]
        if _size(dict(view, messages=candidate)) > _MESSAGE_BYTES:
            break
        view["messages"] = candidate
    window["messages_returned"] = len(view["messages"])
    window["has_older"] = len(view["messages"]) < end
    if view["messages"] and window["has_older"]:
        window["next_before_message_id"] = str(view["messages"][0]["id"])
    trace_ids = {row.get("trace_id") for row in view["messages"] if row.get("trace_id")}
    for row in reversed(traces):
        if row.get("id") not in trace_ids:
            continue
        candidate = [_local_record(row)] + view["traces"]
        if _size(dict(view, traces=candidate)) > _SESSION_BYTES - 2_000:
            break
        view["traces"] = candidate
    for row in reversed(receipts[-8:]):
        candidate = [_local_record(row)] + view["operation_receipts"]
        if _size(dict(view, operation_receipts=candidate)) > _SESSION_BYTES - 2_000:
            break
        view["operation_receipts"] = candidate
    window["traces_returned"] = len(view["traces"])
    window["operation_receipts_returned"] = len(view["operation_receipts"])
    window["details_omitted"] = any(row.get("local_view_omitted_fields") or row.get("content_truncated")
                                    for rows in (view["messages"], view["traces"], view["operation_receipts"])
                                    for row in rows)
    if _size(view) > _SESSION_BYTES:
        raise CampusWebError("会话元数据过大，暂时无法读取历史窗口。", category="response_too_large")
    return view


class AssistantLocalAPI:
    def __init__(self, invoker):
        self.invoker = invoker

    def _invoke(self, action, payload):
        response = self.invoker(action, payload)
        if type(response) is not dict or type(response.get("ok")) is not bool:
            raise CampusWebError("桌面会话返回格式无效。", category="protocol")
        if response["ok"] is not True:
            error = response.get("error") or {}
            raise CampusWebError(
                str(error.get("message") or "桌面会话请求未完成。")[:400],
                category=str(error.get("code") or "application"),
                retryable=bool(error.get("retryable", False)),
            )
        if type(response.get("data")) is not dict:
            raise CampusWebError("桌面会话缺少结果。", category="protocol")
        return response["data"]

    def dispatch(self, operation, arguments, scope):
        if (operation not in OPERATIONS or type(arguments) is not dict
                or set(arguments) - _FIELDS[operation]
                or type(scope) is not str or not scope or len(scope) > 36):
            raise CampusWebError("本机会话请求参数无效。", category="forbidden")
        args = dict(arguments)
        if operation == "assistant_chat_session":
            if "limit" in args and (type(args["limit"]) is not int or not 1 <= args["limit"] <= 100):
                raise CampusWebError("会话历史分页数量无效。", category="invalid_params")
            if "before_message_id" in args and (type(args["before_message_id"]) is not str
                    or not 0 < len(args["before_message_id"]) <= 36):
                raise CampusWebError("会话历史分页消息无效。", category="invalid_params")
        if operation == "assistant_task_status":
            cursor = args.get("after_sequence", 0)
            if type(cursor) is not int or cursor < 0:
                raise CampusWebError("AI 任务事件游标无效。", category="invalid_params")
            snapshot = self._invoke("ai_task_status", dict(task_id=args.get("task_id"), after_sequence=0))
            bindings = [event.get("payload", {}).get("session_id")
                        for event in snapshot.get("events", [])
                        if event.get("kind") == "chat_binding"]
            if not bindings or any(identity != scope for identity in bindings):
                raise CampusWebError("任务不属于当前会话。", category="forbidden")
            if cursor == 0:
                return snapshot
            return self._invoke("ai_task_status", args)
        if args.get("session_id") != scope:
            raise CampusWebError("请求必须绑定原会话。", category="forbidden")
        session = self._invoke("ai_chat_session", {"session_id": scope})
        if session.get("id") != scope:
            raise CampusWebError("原会话未核实。", category="forbidden")
        if operation == "assistant_chat_session":
            return _session_window(session, args)
        if operation == "assistant_chat_stream_start":
            for field in ("model", "thinking_depth", "preset_id"):
                if field not in args and field in session:
                    args[field] = session[field]
        return self._invoke(OPERATIONS[operation], args)
