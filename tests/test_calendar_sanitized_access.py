"""真实凭据脱敏后，日历授权决策仍须正确，并通过写后回读核验。"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.native_calendar import NativeCalendarService, _revision
from sjtu_learning_assistant.sensitive_config import REF, SensitiveConfigVault


NOW = datetime(2026, 12, 21, 7, tzinfo=timezone.utc)
REQUEST = ("Jerry 字节AI救命小贴士 / Jerry ByteDance AI Lifesaving Tips "
           "12月23日 (周三) 11:00 - 12:00 (GMT+8)\n这个会议记一下")


class MemoryCalendar:
    generation = 0

    def __init__(self, authorization):
        self.permission = authorization
        self.rows = {}
        self.writes = 0
        self.reads = []

    def authorization(self):
        return self.permission

    def request_access(self):
        pytest.fail("测试和自然语言执行都不得重新申请权限")

    def default_calendar_id(self):
        return "verified-calendar-id"

    def calendars(self):
        self.reads.append("calendars")
        return [dict(id=self.default_calendar_id(), title="个人日历", writable=True)]

    def events(self, start, end, ids):
        self.reads.append("events")
        return [dict(row) for row in self.rows.values() if row["calendar_id"] in ids]

    def get(self, identity, occurrence_start=None):
        self.reads.append("get")
        return dict(self.rows[identity])

    def save(self, data, event_id=None, span="this", occurrence_start=None):
        self.writes += 1
        row = dict(data, id=event_id or "verified-calendar-event", writable=True,
                   recurring=False, calendar_title="个人日历")
        row["revision"] = _revision(row)
        self.rows[row["id"]] = row
        return dict(row)

    def find_request(self, data, request_id):
        return next((dict(row) for row in self.rows.values()
                     if row.get("request_id") == request_id), None)


class NoModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail("完整明确的日程请求应通过能力执行，不能让模型猜测权限")


@pytest.mark.parametrize("platform", ["darwin", "win32"])
@pytest.mark.parametrize("authorization", ["full_access", "not_determined", "denied"])
def test_sanitized_authorization_uses_verified_boolean_and_never_bypasses_denial(
    tmp_path, platform, authorization,
):
    adapter = MemoryCalendar(authorization)
    service = NativeCalendarService(tmp_path / "calendar.sqlite3", adapter=adapter, platform=platform)
    # 应用开关与系统授权各自核验；denied/not_determined不能通过开关绕过。
    with service._db() as db:
        db.execute("UPDATE config SET enabled=1 WHERE id=1")
    vault = SensitiveConfigVault()
    sanitize = lambda value: vault.safe("sanitized-calendar-session", value, trusted=True)
    engine = create_engine("sqlite://")
    try:
        registry = ReadOnlyToolRegistry(engine, native_calendar=service, now_provider=lambda: NOW,
                                        sanitizer=sanitize, config_vault=vault)
        status = registry.execute("native_calendar_status", {}, tuple(registry.names)).result
        assert status["enabled"] is True
        assert REF.fullmatch(status["authorization"])
        assert status["authorization"] != authorization
        assert status["full_access_granted"] is (authorization == "full_access")
        # 日历修复不能降低通用凭据字段的脱敏要求。
        assert REF.fullmatch(sanitize({"authorization": "Bearer synthetic-access-token"})["authorization"])

        result = AgentLoop(NoModel(), registry, PresetLoader().get("general")).run(
            [dict(role="user", content=REQUEST)], user_text=REQUEST, max_tokens=500, temperature=0,
        )
        names = [row["tool_name"] for row in result.tool_runs]
        if authorization == "full_access":
            assert result.status == "completed"
            assert adapter.writes == 1
            assert names == ["native_calendar_status", "native_calendar_calendars", "native_calendar_events",
                             "native_calendar_save", "native_calendar_get"]
            assert adapter.reads[-1] == "get"
            assert adapter.reads.count("events") == 1 and adapter.reads.count("get") == 1
            assert "已创建日程" in result.content and "2026-12-23 11:00–12:00" in result.content
            saved = next(iter(adapter.rows.values()))
            assert saved["title"] == REQUEST.split(" 12月")[0]
            assert saved["start_at"] == "2026-12-23T11:00:00+08:00"
            assert saved["end_at"] == "2026-12-23T12:00:00+08:00"
            assert saved["calendar_id"] == adapter.default_calendar_id()
            assert saved["alarms"] == []
        else:
            assert result.status == "failed"
            assert adapter.writes == 0 and adapter.rows == {} and adapter.reads == []
            assert names == ["native_calendar_status"]
            assert "未创建" in result.content and "已创建" not in result.content
    finally:
        engine.dispose()
