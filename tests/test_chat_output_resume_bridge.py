from unittest.mock import Mock

import pytest

from desktop_app import DesktopBridge
from sjtu_learning_assistant.dashboard_service import DashboardError


REVISION = "a" * 64
RESUME = {"session_id": "session-1", "content": "继续", "resume_task_id": "task-1", "resume_revision": REVISION}


def test_explicit_resume_forwards_only_original_task_and_session():
    service = Mock()
    snapshot = {"task": {"id": "task-1"}, "after_sequence": 0}
    service.ai_chat_stream_start.return_value = snapshot
    bridge = DesktopBridge(service)
    result = bridge.invoke("ai_chat_stream_start", RESUME)
    assert result["ok"] is True
    assert result["data"] == snapshot
    service.ai_chat_stream_start.assert_called_once_with(
        "session-1", "继续", resume_task_id="task-1", resume_revision=REVISION
    )


def test_plain_continue_and_reads_never_supply_resume_task_id():
    service = Mock()
    service.ai_chat_stream_start.return_value = {"task": {"id": "new"}}
    service.ai_chat_session.return_value = {"resumable_output_task_id": "task-1"}
    service.ai_task_status.return_value = {"task": {"id": "task-1"}}
    bridge = DesktopBridge(service)
    assert bridge.invoke("ai_chat_session", {"session_id": "session-1"})["ok"]
    assert bridge.invoke("ai_task_status", {"task_id": "task-1", "after_sequence": 7})["ok"]
    service.ai_chat_stream_start.assert_not_called()
    assert bridge.invoke("ai_chat_stream_start", {"session_id": "session-1", "content": "继续"})["ok"]
    service.ai_chat_stream_start.assert_called_once_with(
        "session-1", "继续", "auto", "standard", None, None, None
    )


@pytest.mark.parametrize("patch", [
    {"session_id": None}, {"resume_task_id": None}, {"resume_task_id": ""},
    {"resume_task_id": 1}, {"resume_task_id": "x" * 37},
    {"resume_revision": None}, {"resume_revision": 1}, {"resume_revision": "A" * 64},
    {"resume_revision": "a" * 63}, {"resume_revision": "a" * 63 + "\n"},
    {"content": "继续 "}, {"content": "继续回答"}, {"attachment_ids": []},
    {"model": "auto"}, {"thinking_depth": "standard"}, {"preset_id": None},
    {"page_context": {}}, {"skill_ids": []},
])
def test_malformed_resume_never_reaches_service(patch):
    service = Mock()
    bridge = DesktopBridge(service)
    result = bridge.invoke("ai_chat_stream_start", {**RESUME, **patch})
    assert result["ok"] is False and result["error"]["code"] == "resume_unavailable"
    service.ai_chat_stream_start.assert_not_called()


@pytest.mark.parametrize("missing", ["resume_task_id", "resume_revision"])
def test_partial_resume_is_never_a_new_request(missing):
    service = Mock()
    payload = {key: value for key, value in RESUME.items() if key != missing}
    result = DesktopBridge(service).invoke("ai_chat_stream_start", payload)
    assert result["error"]["code"] == "resume_unavailable"
    service.ai_chat_stream_start.assert_not_called()


@pytest.mark.parametrize("category,code", [
    ("resume_unavailable", "resume_unavailable"), ("resume_cancelled", "resume_cancelled"),
    ("some_other_category", "operation_failed"),
])
def test_rejected_resume_does_not_fall_back_to_new_start(category, code):
    service = Mock()
    service.ai_chat_stream_start.side_effect = DashboardError("不可继续。", category=category, retryable=False)
    bridge = DesktopBridge(service)
    result = bridge.invoke("ai_chat_stream_start", RESUME)
    assert result["ok"] is False and result["error"]["code"] == code
    if category.startswith("resume_"):
        assert result["error"]["retryable"] is False
    service.ai_chat_stream_start.assert_called_once_with(
        "session-1", "继续", resume_task_id="task-1", resume_revision=REVISION
    )
