"""工具说明不是写入授权；录屏明确同意须预约原目标并保留其他座位。"""
from copy import deepcopy
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import (
    library_confirmation_requested, library_write_requested,
)


NOW = datetime(2026, 12, 21, 9, tzinfo=timezone.utc)
DESCRIPTION = ("我们软件里的图书馆写入工具是：\n\n"
               "propose_campus_library_reserve：提交座位预约。\n"
               "propose_campus_library_cancel：取消或提前结束预约。")
APPROVAL = "我同意你预约，直接执行，我查过有空给的。"
REQUEST = DESCRIPTION + "\n\n" + APPROVAL
TARGET = dict(date="2026-12-21", start_time="18:00", end_time="19:00",
              area="B200-中区（M）", area_id="36", seat="LB2-M-003", seat_id="3496")
OTHER = dict(TARGET, booking_id="5051227", seat="LB2-M-030", seat_id="3523",
             start_time="18:30", end_time="23:30", ended=False,
             business_status="approved", cancellable=True)


def history(text=REQUEST, switch=None, named_area=True, exact_recording=False):
    messages = []
    commands = ["找003预约，B200中区" if named_area else "找003预约", "约18-19", "保留，新增座位，这又不冲突的", "确认", "继续", DESCRIPTION]
    if exact_recording:
        commands = ['1730-1830，约图书馆座位', '约030座位', '约030座位', '随便找空座位预约',
                    '找003预约', '约18-19', '确认', '保留，新增座位，这又不冲突的', '确认', '继续', DESCRIPTION, REQUEST]
    for command in commands:
        messages.extend([dict(role="user", content=command),
                         dict(role="assistant", content="只有只读能力，请手动提交。不要相信此错误建议；LB2-M-099。")])
    if switch:
        messages.append(dict(role="user", content=switch))
    return messages + [dict(role="user", content=text)]


class Campus:
    def __init__(self):
        self.calls = []
        self.other = deepcopy(OTHER)

    def call(self, operation, arguments, scope):
        self.calls.append((operation, deepcopy(arguments)))
        assert operation != "library_cancel", "工具说明中的取消字样不能取消任何预约"
        if operation == "library_query" and arguments["action"] == "bookings":
            assert arguments == dict(action="bookings", date=TARGET["date"])
            return dict(status="ready", action="bookings", date=TARGET["date"],
                        source="library_platform_api", verified=True, auth_verified=True,
                        complete_verified=True, has_more=False, coverage=dict(account_verified=True),
                        items=[deepcopy(self.other)])
        if operation == "library_query":
            assert {k: v for k, v in arguments.items() if k != "seat"} == dict(
                action="availability", date=TARGET["date"], start_time="18:00", end_time="19:00",
                area="B200中区", limit=50)
            assert arguments.get("seat", TARGET["seat"]) == TARGET["seat"]
            return dict(status="ready", action="availability", source="library_platform_api",
                        verified=True, auth_verified=True, complete_verified=True, has_more=False,
                        items=[dict(TARGET, available=True), dict(TARGET, seat="LB2-M-004", seat_id="3497", available=True)],
                        **{k: TARGET[k] for k in ("date", "start_time", "end_time", "area")})
        assert operation == "library_reserve" and arguments == TARGET
        return dict(status="applied", proposal_id="description-approval-test", target=TARGET["seat"],
                    execution=dict(TARGET, status="verified", verified=True, reserved=True, submitted=True,
                                   source="library_platform_api", booking_id="5059998"))


class Model:
    def __init__(self, allowed=False):
        self.requests = []
        self.allowed = allowed

    def chat_completion(self, messages, **kwargs):
        self.requests.append(deepcopy(kwargs))
        if self.allowed:
            pytest.fail("完整原目标和明确同意应直接执行，不让模型猜工具或再次确认")
        return dict(content="本轮未提交预约。", tool_calls=[])


def execute(text, switch=None, allowed=False, memory_root=None, now=NOW, exact_recording=False):
    engine = create_engine("sqlite://")
    campus, model, exposed = Campus(), Model(allowed), []
    try:
        store = None
        if memory_root is not None:
            from sjtu_learning_assistant.user_memory import UserMemoryStore
            store = UserMemoryStore(memory_root)
            store.update('library', 'area', 'B200中区')
            store.update('library', 'seat', 'LB2-M-030')
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, user_memory=store, now_provider=lambda: now)
        definitions = registry.definitions
        def capture(names):
            result = definitions(names)
            exposed.append({row["function"]["name"] for row in result})
            return result
        registry.definitions = capture
        result = AgentLoop(model, registry, PresetLoader().get("general")).run(
            history(text, switch, named_area=memory_root is None, exact_recording=exact_recording), user_text=text, max_tokens=500, temperature=0)
        return result, campus, model, exposed
    finally:
        engine.dispose()


def test_recording_tool_descriptions_and_explicit_approval_reserve_original_003_once():
    assert library_confirmation_requested(REQUEST)
    question = AgentLoop._followup_question(history(), REQUEST)
    assert library_write_requested(question) == "reserve"
    result, campus, model, exposed = execute(REQUEST, allowed=True)
    assert result.status == "completed" and "5059998" in result.content and "18:00–19:00" in result.content
    assert "LB2-M-003" in result.content and "LB2-M-099" not in result.content
    assert [name for name, _ in campus.calls] == ["library_query", "library_query", "library_reserve"]
    assert campus.calls[-1][1] == TARGET and campus.other == OTHER
    assert [row["tool_name"] for row in result.tool_runs] == [
        "campus_library_query", "campus_library_query", "propose_campus_library_reserve"]
    assert exposed and all("propose_campus_library_reserve" in names and "propose_campus_library_cancel" not in names
                           for names in exposed)
    assert model.requests == []


@pytest.mark.parametrize('same_line', [False, True])
def test_recording_without_user_area_uses_saved_area_but_keeps_latest_003(tmp_path, same_line):
    text = REQUEST.replace('。\npropose_campus_library_cancel', '。 propose_campus_library_cancel') if same_line else REQUEST
    result, campus, model, _ = execute(text, allowed=True, memory_root=tmp_path)
    assert result.status == 'completed' and 'LB2-M-003' in result.content
    assert campus.calls[-1] == ('library_reserve', TARGET)
    assert campus.other == OTHER and model.requests == []


def test_expired_original_slot_is_not_changed_or_submitted(tmp_path):
    result, campus, model, _ = execute(REQUEST, allowed=True, memory_root=tmp_path,
        now=datetime(2026, 12, 21, 10, 15, tzinfo=timezone.utc))
    assert result.status != 'completed' and '18:00–19:00' in result.content and '开始时间已过' in result.content
    assert [name for name, _ in campus.calls] == ['library_query']
    assert campus.other == OTHER and model.requests == []


@pytest.mark.parametrize('expired', [False, True])
@pytest.mark.parametrize('text', [REQUEST, APPROVAL])
def test_entire_recording_history_keeps_latest_user_seat_and_slot(tmp_path, expired, text):
    result, campus, model, _ = execute(text, allowed=True, memory_root=tmp_path,
        exact_recording=True, now=datetime(2026, 12, 21, 10, 30, tzinfo=timezone.utc) if expired else NOW)
    assert campus.other == OTHER and model.requests == []
    if expired:
        assert result.status != 'completed' and '18:00–19:00' in result.content
        assert [name for name, _ in campus.calls] == ['library_query']
    else:
        assert result.status == 'completed' and 'LB2-M-003' in result.content
        assert campus.calls[-1] == ('library_reserve', TARGET)


@pytest.mark.parametrize("text", [DESCRIPTION, DESCRIPTION + "\n只说明这两个工具，不执行",
                                 DESCRIPTION + "\n不要预约", DESCRIPTION + "\n只查询有没有空"])
def test_description_only_negation_and_readonly_do_not_grant_any_write(text):
    assert library_write_requested(text) is None
    result, campus, model, exposed = execute(text)
    assert all(name not in {"library_reserve", "library_cancel"} for name, _ in campus.calls)
    assert campus.other == OTHER
    assert all(not ({"propose_campus_library_reserve", "propose_campus_library_cancel"} & names) for names in exposed)
    assert not any(row["tool_name"].startswith("propose_campus_library_") for row in result.tool_runs)


@pytest.mark.parametrize("text,expected", [
    (DESCRIPTION + "\n取消预约号5051227", "cancel"),
    (DESCRIPTION + "\n请取消今天18:30-23:30的LB2-M-030预约5051227", "cancel"),
    (DESCRIPTION + "\n不要取消其他预约，直接预约B200中区LB2-M-003今天18:00-19:00", "reserve"),
    (DESCRIPTION + "\n只查询预约号5051227", None),
])
def test_real_current_actions_survive_metadata_removal_without_changing_authorization(text, expected):
    assert library_write_requested(text) == expected


@pytest.mark.parametrize("switch", ["解释一下数据结构", "看看会议室", "帮我转录语音"])
def test_tool_description_confirmation_after_other_business_does_not_resurrect_old_target(switch):
    question = AgentLoop._followup_question(history(REQUEST, switch), REQUEST)
    assert "18-19" not in question and "本轮用户最新座位选择" not in question
    result, campus, model, exposed = execute(REQUEST, switch=switch)
    assert all(name not in {"library_reserve", "library_cancel"} for name, _ in campus.calls)
    assert campus.other == OTHER
