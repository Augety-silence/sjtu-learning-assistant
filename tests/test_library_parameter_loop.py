"""录屏原话通过普通聊天入口执行固定取消流程，免模型猜工具。"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry

NOW = datetime(2026, 12, 21, 13, 49, tzinfo=timezone.utc)
TARGET = dict(booking_id="900001", date="2026-12-21", start_time="22:00", end_time="23:00",
              seat="SYN-M-005", seat_id="4005", area="B200-中区（M）", area_id="36")


class NoModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail("明确取消应由参数脚本执行，不调用模型猜工具")


class Campus:
    def __init__(self, *, multiple=False, incomplete=False, unknown=False, pending=False):
        self.multiple, self.incomplete, self.unknown, self.pending = multiple, incomplete, unknown, pending
        self.calls = []

    def call(self, operation, args, scope):
        self.calls.append((operation, dict(args)))
        if operation == "library_query":
            assert args.get("action") == "bookings"
            assert "booking_id" not in args
            rows = [dict(TARGET, business_status="active", ended=False, cancellable=True, endable=True)]
            rows += [dict(TARGET, booking_id=str(900010 + i), business_status="ended", ended=True,
                          cancellable=False, endable=False) for i in range(15)]
            if self.multiple:
                rows.append(dict(TARGET, booking_id="900002", business_status="approved", ended=False,
                                 cancellable=True, endable=False))
            return dict(status="ready", action="bookings", source="library_platform_api",
                        date=args.get("date"), verified=True, auth_verified=True,
                        complete_verified=not self.incomplete, has_more=self.incomplete,
                        coverage=dict(account_verified=True, begin_date=args.get("date"),
                                      end_date=args.get("date")), items=rows)
        assert operation == "library_cancel"
        assert args == TARGET
        if self.pending:
            return dict(status="pending", proposal_id="synthetic-proposal", target="campus_web")
        return dict(status="applied", proposal_id="synthetic-proposal", target="campus_web", execution=dict(
            TARGET, status="unknown" if self.unknown else "verified", source="library_platform_api",
            verified=not self.unknown, submitted=True, cancelled=not self.unknown))


def run(text, campus):
    engine = create_engine("sqlite://")
    try:
        _, presets = PresetLoader().load()
        return AgentLoop(NoModel(), ReadOnlyToolRegistry(engine, campus_web=campus,
            now_provider=lambda: NOW), presets["general"]).run([dict(role="user", content=text)],
                                                             user_text=text, max_tokens=500, temperature=0)
    finally:
        engine.dispose()


@pytest.mark.parametrize("text", ["取消现在的图书馆预约", "取消在图书馆的预约",
                                  "帮我取消掉这个图书馆预约", "取消我在图书馆的预约"])
def test_ordinary_single_target_cancels_once_after_full_official_records(text):
    campus = Campus()
    result = run(text, campus)
    assert result.status == "completed"
    assert "已取消" in result.content and "900001" in result.content
    assert [op for op, _ in campus.calls] == ["library_query", "library_cancel"]


def test_multiple_valid_targets_do_not_select_one_from_order_or_model():
    campus = Campus(multiple=True)
    result = run("取消现在的图书馆预约", campus)
    assert "预约号" in result.content and "已取消" not in result.content
    assert [op for op, _ in campus.calls] == ["library_query"]


def test_explicit_active_filter_is_applied_to_complete_official_records():
    campus = Campus(multiple=True)
    result = run("取消图书馆生效中的那条预约", campus)
    assert result.status == "completed" and "900001" in result.content
    assert [op for op, _ in campus.calls] == ["library_query", "library_cancel"]


def test_incomplete_records_never_submit_cancel():
    campus = Campus(incomplete=True)
    result = run("取消现在的图书馆预约", campus)
    assert "已取消" not in result.content
    assert [op for op, _ in campus.calls] == ["library_query"]


def test_unknown_write_keeps_original_target_and_does_not_retry():
    campus = Campus(unknown=True)
    result = run("取消现在的图书馆预约", campus)
    assert result.status != "completed" and "已取消" not in result.content
    assert [op for op, _ in campus.calls] == ["library_query", "library_cancel"]


def test_confirmation_mode_keeps_concrete_proposal():
    campus = Campus(pending=True)
    result = run("取消现在的图书馆预约", campus)
    assert "已取消" not in result.content
    assert [op for op, _ in campus.calls] == ["library_query", "library_cancel"]


def test_official_read_failure_does_not_repeat_or_fill_context():
    from sjtu_learning_assistant.campus_web import CampusWebError

    class Offline(Campus):
        def call(self, operation, args, scope):
            self.calls.append((operation, dict(args)))
            raise CampusWebError("官网暂时不可用", category="connection", retryable=False)

    campus = Offline()
    result = run("取消现在的图书馆预约", campus)
    assert "已取消" not in result.content
    assert [op for op, _ in campus.calls] == ["library_query"]
