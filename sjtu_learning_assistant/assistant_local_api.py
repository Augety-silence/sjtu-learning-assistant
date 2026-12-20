"""本机普通会话入口；只转发桌面桥，不补业务目标或改变授权。"""
from __future__ import annotations

from .campus_web import CampusWebError


OPERATIONS = {
    "assistant_chat_session": "ai_chat_session",
    "assistant_chat_stream_start": "ai_chat_stream_start",
    "assistant_chat_steer": "ai_chat_steer",
    "assistant_task_status": "ai_task_status",
}
_FIELDS = {
    "assistant_chat_session": {"session_id"},
    "assistant_chat_stream_start": {
        "session_id", "content", "model", "thinking_depth", "preset_id",
        "attachment_ids", "page_context", "skill_ids",
    },
    "assistant_chat_steer": {
        "session_id", "task_id", "content", "request_id", "attachment_ids",
    },
    "assistant_task_status": {"task_id", "after_sequence"},
}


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
            return session
        if operation == "assistant_chat_stream_start":
            for field in ("model", "thinking_depth", "preset_id"):
                if field not in args and field in session:
                    args[field] = session[field]
        return self._invoke(OPERATIONS[operation], args)
