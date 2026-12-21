"""业务工具故障须可见，动态加载不能丢失真实日历标识约束。"""
from copy import deepcopy
import json

import pytest

from sjtu_learning_assistant.agent_runtime.loop import AgentLoop
from sjtu_learning_assistant.agent_runtime.presets import AgentPreset
from sjtu_learning_assistant.agent_runtime.tool_budget import DISCOVER
from sjtu_learning_assistant.agent_runtime.tools import ToolExecution
from sjtu_learning_assistant.ai_classifier import AIClassificationError, AIToolsUnsupportedError


def definition(name, properties=None):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": "",
            "parameters": {
                "type": "object",
                "properties": properties or {},
                "additionalProperties": False,
            },
        },
    }


def test_calendar_id_constraints_survive_late_dynamic_tool_loading():
    actual_id = "verified-default-calendar-id"

    class Registry:
        ordered_names = ("native_calendar_calendars", *(f"other_{i}" for i in range(70)),
                         "native_calendar_save")
        names = frozenset(ordered_names)

        def definitions(self, allowed):
            return [definition(name, {"calendar_id": {"type": "string"}}
                               if name == "native_calendar_save" else {})
                    for name in self.ordered_names if name in allowed]

        def execute(self, name, arguments, allowed):
            assert name in allowed
            # 此回归只读取日历清单，不能提交任何日历写入。
            assert name == "native_calendar_calendars"
            return ToolExecution(name, {"items": [
                {"id": actual_id, "title": "个人日历", "writable": True},
                {"id": "read-only-subscription", "title": "订阅", "writable": False},
            ]}, {}, {})

    class Client:
        def __init__(self):
            self.requests = []

        def chat_completion(self, messages, **kwargs):
            self.requests.append(deepcopy(kwargs))
            definitions = kwargs.get("tools") or []
            names = {item["function"]["name"] for item in definitions}
            if len(self.requests) == 1:
                assert DISCOVER in names
                assert "native_calendar_save" not in names
                name, arguments = "native_calendar_calendars", {}
            elif len(self.requests) == 2:
                name, arguments = DISCOVER, {"names": ["native_calendar_save"]}
            else:
                save = next(item["function"] for item in definitions
                            if item["function"]["name"] == "native_calendar_save")
                assert save["parameters"]["properties"]["calendar_id"]["enum"] == [actual_id]
                return {"content": "已核对当前能力。", "tool_calls": []}
            return {"tool_calls": [{"id": f"call-{len(self.requests)}", "type": "function",
                                    "function": {"name": name, "arguments": json.dumps(arguments)}}]}

    registry, client = Registry(), Client()
    preset = AgentPreset("general", "综合助手", "", registry.ordered_names, "")
    question = "执行可用的能力检查"
    result = AgentLoop(client, registry, preset).run(
        [{"role": "user", "content": question}], user_text=question,
        max_tokens=300, temperature=0,
    )
    assert result.status == "completed"
    assert len(client.requests) == 3
    assert [row["tool_name"] for row in result.tool_runs] == ["native_calendar_calendars", DISCOVER]


@pytest.mark.parametrize("name", ["native_calendar_status", "native_calendar_get", "native_calendar_save"])
def test_native_calendar_tool_rejection_does_not_silently_retry_without_tools(name):
    class Registry:
        names = frozenset({name})

    class Client:
        def __init__(self):
            self.requests = []

        def chat_completion(self, messages, **kwargs):
            self.requests.append(deepcopy(kwargs))
            if len(self.requests) == 1:
                raise AIToolsUnsupportedError("模型接口拒绝工具参数。")
            return {"content": "已经记下了。", "tool_calls": []}

    client = Client()
    preset = AgentPreset("general", "综合助手", "", tuple(Registry.names), "")
    loop = AgentLoop(client, Registry(), preset)
    with pytest.raises(AIClassificationError) as error:
        loop._call_model([{"role": "user", "content": "帮我记一下会议"}],
                         [definition(name)], 300, 0, None)
    assert error.value.category == "unsupported_tools"
    assert len(client.requests) == 1
