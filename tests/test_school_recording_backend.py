"""交大录播适配：真实HTTP契约、持久化收据和查询恢复，不访问真实网络。"""
import hashlib
import json
from unittest.mock import Mock

import httpx
import pytest

from sjtu_learning_assistant.sjtu_transcription import (
    BASE, SchoolRecordingBackend, SchoolTranscriptionRequestError, TranscriptionClient,
)

TASK = "17b28d5a-77ac-40e9-aa87-9ca9a58cbaf7"
OTHER_TASK = "26a8be7a-3615-4a74-a6aa-770d8838c941"
ROWS = [{"name": "JAAuthCookie", "value": "synthetic-test-session", "domain": ".sjtu.edu.cn", "path": "/"}]
REQUEST = "school-recording-001"


def backend(handler, snapshot=lambda: ROWS):
    return SchoolRecordingBackend(snapshot, client_factory=lambda rows: TranscriptionClient(
        rows, transport=httpx.MockTransport(handler)))


def audio(tmp_path):
    path = tmp_path / "lecture.m4a"
    path.write_bytes(b"synthetic-audio")
    return path


def test_identity_uses_saved_school_session_without_network_or_key():
    calls = []
    client = backend(lambda request: calls.append(request))
    result = client.identity()
    assert result == dict(provider="sjtu", endpoint=BASE, model="交大转录",
                          account_scope=result["account_scope"], session_scope=result["session_scope"], scope_kind="session")
    assert len(result["account_scope"]) == 64
    assert "synthetic-test-session" not in json.dumps(result)
    assert calls == []


def test_upload_once_and_restart_reads_only_saved_task_id(tmp_path):
    calls = []
    def handler(request):
        calls.append(request)
        assert "Bearer" not in request.headers.get("authorization", "")
        if request.method == "POST":
            assert request.url.path == "/ai/file/audioVideo/upload"
            payload = request.read()
            assert b'name="file"' in payload and b"synthetic-audio" in payload
            assert b'name="model"' not in payload
            return httpx.Response(200, json={"errno": 0, "data": TASK + ".m4a"})
        return httpx.Response(200, json={"errno": 0, "data": [
            {"id": TASK, "dealMark": 2, "originalText": "原始识别文字", "destText": "不要优化"}]})
    binding = backend(handler)
    first = binding.submit(audio(tmp_path), REQUEST, expected_scope=binding.identity()["session_scope"])
    assert first["status"] == "submitted"
    assert first["task_id"] == TASK
    assert first["receipt"]["audio_sha256"] == hashlib.sha256(b"synthetic-audio").hexdigest()
    receipt_path = tmp_path / "receipt.json"
    receipt_path.write_text(json.dumps(first["receipt"]))
    assert "synthetic-test-session" not in receipt_path.read_text()
    restarted = backend(handler)
    result = restarted.poll(TASK, receipt=json.loads(receipt_path.read_text()))
    assert result["status"] == "completed" and result["task_id"] == TASK
    assert result["original_text"] == "原始识别文字" and not result["session_changed"]
    assert [request.method for request in calls].count("POST") == 1


@pytest.mark.parametrize("state", [0, 1, 7])
def test_pending_and_unknown_states_do_not_reupload_or_expose_text(state):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"errno": 0, "data": [
            {"id": TASK, "dealMark": state, "originalText": "尚未完成的文字"}]})
    result = backend(handler).poll(TASK)
    assert result["status"] == "pending"
    assert "original_text" not in result
    assert all(request.method == "GET" for request in calls)


@pytest.mark.parametrize("rows", [[], [{"id": OTHER_TASK, "dealMark": 2}],
    [{"id": TASK, "dealMark": 0}, {"id": TASK, "dealMark": 2, "originalText": "有歧义"}]])
def test_partial_list_cannot_prove_task_missing(rows):
    result = backend(lambda request: httpx.Response(200, json={"errno": 0, "data": rows})).poll(TASK)
    assert result["status"] == "pending"
    assert result["error_code"] in {"school_task_not_visible", "school_task_ambiguous"}


def test_paginated_unrecognized_response_does_not_claim_loss_or_guess_query():
    calls = []
    def handler(request):
        calls.append(request)
        assert not request.url.query
        return httpx.Response(200, json={"errno": 0, "data": {"items": [], "total": 100}})
    result = backend(handler).poll(TASK)
    assert result["status"] == "pending"
    assert all(request.method == "GET" for request in calls)


@pytest.mark.parametrize("status", [403, 502])
def test_poll_login_or_network_failure_preserves_known_task(status):
    result = backend(lambda request: httpx.Response(status)).poll(TASK)
    assert result["status"] == "pending" and result["task_id"] == TASK
    assert result["error_code"] == ("school_login_required" if status == 403 else "school_http_error")


@pytest.mark.parametrize("record", [
    {"id": TASK, "dealMark": 3, "originalText": "private upstream detail"},
    {"id": TASK, "dealMark": 2, "originalText": "转录失败"},
    {"id": TASK, "dealMark": 2, "originalText": ""},
])
def test_only_valid_completed_original_text_is_published(record):
    result = backend(lambda request: httpx.Response(200, json={"errno": 0, "data": [record]})).poll(TASK)
    assert result["status"] in {"failed", "pending"}
    assert "original_text" not in result and "private upstream detail" not in json.dumps(result)


@pytest.mark.parametrize("upload", ["network", "invalid_id", "business", "403"])
def test_unconfirmed_upload_never_reposts_or_infers_success(tmp_path, upload):
    calls = []
    def handler(request):
        calls.append(request)
        if request.method == "POST":
            if upload == "network":
                raise httpx.ReadTimeout("private transport data", request=request)
            if upload == "403": return httpx.Response(403)
            return httpx.Response(200, json={"errno": 0 if upload == "invalid_id" else -1,
                                             "data": "invalid-task", "errmsg": "private upstream data"})
        return httpx.Response(200, json={"errno": 0, "data": []})
    client = backend(handler)
    result = client.submit(audio(tmp_path), REQUEST)
    assert result["status"] == "outcome_unknown" and result["submitted"] is None
    assert "receipt" not in result and "private" not in json.dumps(result)
    assert client.reconcile(REQUEST)["status"] == "outcome_unknown"
    assert [request.method for request in calls].count("POST") == 1


def test_receipt_reconciliation_uses_only_get_without_any_audio_file(tmp_path):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"errno": 0, "data": [
            {"id": TASK, "dealMark": 2, "originalText": "任务结果"}]})
    client = backend(handler)
    receipt = dict(version=1, provider="sjtu", request_id=REQUEST, task_id=TASK,
                   session_scope=client.identity()["session_scope"], audio_sha256="a" * 64)
    assert client.reconcile(REQUEST, receipt)["status"] == "completed"
    assert all(request.method == "GET" for request in calls)


def test_invalid_or_mismatched_receipt_cannot_query_or_upload():
    calls = []
    client = backend(lambda request: calls.append(request))
    receipt = dict(version=1, provider="sjtu", request_id=REQUEST, task_id=TASK,
                   session_scope=client.identity()["session_scope"], audio_sha256="a" * 64)
    assert client.poll(OTHER_TASK, receipt)["error_code"] == "school_receipt_mismatch"
    assert client.reconcile("different-request", receipt)["status"] == "outcome_unknown"
    assert client.poll(TASK, dict(receipt, version=True))["error_code"] == "school_receipt_invalid"
    assert client.reconcile(REQUEST, dict(receipt, cookies="private"))["error_code"] == "school_receipt_invalid"
    assert calls == []


def test_session_change_only_checks_exact_known_task_without_reupload():
    calls = []
    client = backend(lambda request: calls.append(request))
    receipt = dict(version=1, provider="sjtu", request_id=REQUEST, task_id=TASK,
                   session_scope=client.identity()["session_scope"], audio_sha256="a" * 64)
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"errno": 0, "data": [
            {"id": OTHER_TASK, "dealMark": 2, "originalText": "其他任务"}]})
    changed = backend(handler, snapshot=lambda: [{**ROWS[0], "value": "new-session"}])
    result = changed.poll(TASK, receipt)
    assert result["error_code"] == "school_session_changed" and "original_text" not in result
    assert all(request.method == "GET" for request in calls)


def test_session_change_before_post_prevents_upload(tmp_path):
    client = Mock()
    client.connect.return_value = []
    snapshots = iter([ROWS, [{**ROWS[0], "value": "new-session"}]])
    binding = SchoolRecordingBackend(lambda: next(snapshots), client_factory=lambda rows: client)
    expected_scope = backend(lambda request: None).identity()["session_scope"]
    result = binding.submit(audio(tmp_path), REQUEST, expected_scope=expected_scope)
    assert result["submitted"] is False and result["error_code"] == "school_session_changed"
    client.upload.assert_not_called()


def test_session_changed_before_submit_cannot_upload_for_reserved_scope(tmp_path):
    expected_scope = backend(lambda request: None).identity()["session_scope"]
    factory = Mock()
    binding = SchoolRecordingBackend(lambda: [{**ROWS[0], "value": "already-changed"}], client_factory=factory)
    result = binding.submit(audio(tmp_path), REQUEST, expected_scope=expected_scope)
    assert result["status"] == "failed" and result["submitted"] is False
    assert result["error_code"] == "school_session_changed"
    factory.assert_not_called()


def test_invalid_reserved_scope_never_uploads(tmp_path):
    factory = Mock()
    binding = SchoolRecordingBackend(lambda: ROWS, client_factory=factory)
    result = binding.submit(audio(tmp_path), REQUEST, expected_scope="invalid")
    assert result["status"] == "failed" and result["submitted"] is False
    assert result["error_code"] == "school_session_scope_invalid"
    factory.assert_not_called()


def test_renewed_session_can_read_same_uuid_when_platform_confirms_access():
    old = backend(lambda request: None)
    receipt = dict(version=1, provider="sjtu", request_id=REQUEST, task_id=TASK,
                   session_scope=old.identity()["session_scope"], audio_sha256="a" * 64)
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"errno": 0, "data": [
            {"id": TASK, "dealMark": 2, "originalText": "同一任务原文"}]})
    renewed = backend(handler, snapshot=lambda: [{**ROWS[0], "value": "renewed-session"}])
    result = renewed.poll(TASK, receipt)
    assert result["status"] == "completed" and result["session_changed"]
    assert result["original_text"] == "同一任务原文"
    assert all(request.method == "GET" for request in calls)


def test_session_switch_during_query_does_not_expose_previous_accounts_text():
    snapshots = iter([ROWS, [{**ROWS[0], "value": "other-session"}]])
    client = backend(lambda request: httpx.Response(200, json={"errno": 0, "data": [
        {"id": TASK, "dealMark": 2, "originalText": "不可跨会话返回"}]}), snapshot=lambda: next(snapshots))
    result = client.poll(TASK)
    assert result["status"] == "pending" and result["error_code"] == "school_session_changed"
    assert "original_text" not in result


def test_more_than_32_external_receipts_require_no_cache_or_age_window():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"errno": 0, "data": [
            {"id": TASK, "dealMark": 2, "originalText": "持久化任务"}]})
    scope = backend(handler).identity()["session_scope"]
    for index in range(40):
        receipt = dict(version=1, provider="sjtu", request_id=f"recording-{index:03}", task_id=TASK,
                       session_scope=scope, audio_sha256="a" * 64)
        assert backend(handler).reconcile(receipt["request_id"], receipt)["status"] == "completed"
    assert len(calls) == 40 and all(request.method == "GET" for request in calls)


def test_known_uuid_survives_client_cleanup_failure(tmp_path):
    client = Mock()
    client.upload.return_value = TASK
    client.close.side_effect = RuntimeError("cleanup")
    result = SchoolRecordingBackend(lambda: ROWS, client_factory=lambda rows: client).submit(audio(tmp_path), REQUEST)
    assert result["status"] == "submitted" and result["receipt"]["task_id"] == TASK


def test_missing_school_session_does_not_try_any_key_or_network(tmp_path):
    factory = Mock()
    client = SchoolRecordingBackend(lambda: [], client_factory=factory)
    with pytest.raises(SchoolTranscriptionRequestError): client.identity()
    result = client.submit(audio(tmp_path), REQUEST)
    assert result["status"] == "failed" and result["submitted"] is False
    assert result["error_code"] == "school_login_required"
    factory.assert_not_called()
