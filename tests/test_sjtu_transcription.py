import os
"""验证真实上传/查询契约、单次上传、账号隔离和旧配置兼容。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import json
import httpx
import pytest

from sjtu_learning_assistant.asr_service import ASRError
from sjtu_learning_assistant.sjtu_transcription import SchoolTranscription, TranscriptionClient

TASK = "17b28d5a-77ac-40e9-aa87-9ca9a58cbaf7"
ROWS = [{"name": "JAAuthCookie", "value": "synthetic-test-session", "domain": ".sjtu.edu.cn", "path": "/"}]


def audio(tmp_path):
    file = tmp_path / "sample.m4a"
    file.write_bytes(b"synthetic-audio")
    return file


def service(tmp_path, handler, **options):
    return SchoolTranscription(tmp_path, lambda: ROWS, client_factory=lambda rows: TranscriptionClient(rows, transport=httpx.MockTransport(handler)), **options)


def test_upload_contract_only_original_text(tmp_path):
    calls = []
    def handler(request):
        calls.append(request)
        assert "Bearer" not in request.headers.get("authorization", "")
        if request.method == "POST":
            assert request.url.path == "/ai/file/audioVideo/upload"
            body = request.read()
            assert b'name="file"' in body and b'synthetic-audio' in body
            assert b'name="model"' not in body
            return httpx.Response(200, json={"errno": "0", "data": TASK + ".m4a"})
        assert request.url.path == "/ai/file/audioVideo/list"
        return httpx.Response(200, json={"errno": 0, "data": [{"id": TASK, "dealMark": 2, "originalText": "原始识别文字", "destText": "不应返回的优化文字"}]})
    binding = service(tmp_path, handler)
    assert binding.transcribe(audio(tmp_path))["text"] == "原始识别文字"
    assert [r.method for r in calls].count("POST") == 1
    data = binding.path.read_text()
    assert "synthetic-test-session" not in data and "原始识别文字" not in data
    if os.name == 'posix': assert binding.path.stat().st_mode & 0o077 == 0


def test_pending_task_resumed_across_restart_without_upload(tmp_path):
    posts = []
    state = [0]
    def handler(request):
        if request.method == "POST":
            posts.append(request)
            return httpx.Response(200, json={"errno": 0, "data": TASK + ".m4a"})
        return httpx.Response(200, json={"errno": 0, "data": [{"id": TASK, "dealMark": state[0], "originalText": "已完成"}]})
    path = audio(tmp_path)
    with pytest.raises(ASRError, match="任务ID已保留"):
        service(tmp_path, handler, wait_seconds=0).transcribe(path)
    state[0] = 2
    assert service(tmp_path, handler).transcribe(path)["text"] == "已完成"
    assert len(posts) == 1


def test_processing_states_and_task_id_matching(tmp_path):
    states = iter([0, 1, 2])
    count = [0]
    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json={"errno": 0, "data": TASK + ".m4a"})
        count[0] += 1
        rows = [] if count[0] == 1 else [{"id": TASK, "dealMark": next(states), "originalText": "正确任务"}]
        return httpx.Response(200, json={"errno": 0, "data": [{"id": "other", "dealMark": 2, "originalText": "别人的文字"}, *rows]})
    assert service(tmp_path, handler, sleep=lambda _: None).transcribe(audio(tmp_path))["text"] == "正确任务"
    assert count[0] == 4


@pytest.mark.parametrize("state,text", [(3, ""), (2, ""), (2, "转录失败"), (7, "异常")])
def test_failed_or_empty_tasks_are_errors(tmp_path, state, text):
    def handler(request):
        return httpx.Response(200, json={"errno": 0, "data": TASK + ".m4a" if request.method == "POST" else [{"id": TASK, "dealMark": state, "originalText": text}]})
    with pytest.raises(ASRError):
        service(tmp_path, handler).transcribe(audio(tmp_path))


@pytest.mark.parametrize("status,body", [(200, {"errno": -1, "errmsg": "private response"}), (403, {}), (502, {})])
def test_http_success_does_not_mean_business_success(status, body):
    with pytest.raises(ASRError) as failure:
        TranscriptionClient._json(httpx.Response(status, json=body))
    assert "private response" not in str(failure.value)


def test_authenticated_bootstrap_and_cookie_domain_filter():
    seen = []
    def handler(request):
        seen.append(request)
        if request.url.path.endswith("/list"):
            return httpx.Response(401) if len(seen) == 1 else httpx.Response(200, json={"errno": 0, "data": []})
        if request.url.host == "translate.sjtu.edu.cn":
            return httpx.Response(302, headers={"location": "https://jaccount.sjtu.edu.cn/callback"})
        return httpx.Response(200)
    client = TranscriptionClient(ROWS + [{"domain": ".example.com", "name": "foreign", "value": "secret", "path": "/"}], transport=httpx.MockTransport(handler))
    assert client.connect() == []
    assert len(seen) == 4
    assert all("foreign" not in req.headers.get("cookie", "") for req in seen)
    client.close()


def test_redirect_to_untrusted_host_is_not_followed():
    client = TranscriptionClient(ROWS, transport=httpx.MockTransport(lambda request: httpx.Response(401) if request.url.path.endswith("/list") else httpx.Response(302, headers={"location": "https://example.com/"})))
    with pytest.raises(ASRError, match="认证跳转"):
        client.connect()
    client.close()


def test_network_failure_does_not_repost(tmp_path):
    posts = []
    def handler(request):
        if request.method == "POST":
            posts.append(request)
            raise httpx.ReadTimeout("private detail", request=request)
        return httpx.Response(200, json={"errno": 0, "data": []})
    with pytest.raises(ASRError, match="未自动重传"):
        service(tmp_path, handler).transcribe(audio(tmp_path))
    assert len(posts) == 1


def test_account_switch_blocks_upload(tmp_path):
    client = Mock()
    snapshot = Mock(side_effect=[ROWS, [{**ROWS[0], "value": "different-session"}]])
    binding = SchoolTranscription(tmp_path, snapshot, client_factory=lambda rows: client)
    with pytest.raises(ASRError, match="账户已改变"):
        binding.transcribe(audio(tmp_path))
    client.upload.assert_not_called()


def test_reset_blocks_result(tmp_path):
    client = Mock()
    binding = SchoolTranscription(tmp_path, lambda: ROWS, client_factory=lambda rows: client)
    client.connect.side_effect = binding.reset
    with pytest.raises(ASRError, match="取消"):
        binding.transcribe(audio(tmp_path))
    client.upload.assert_not_called()


def test_cache_write_failure_keeps_task_in_memory(tmp_path):
    client = Mock()
    client.upload.return_value = TASK
    client.records.return_value = [{"id": TASK, "dealMark": 0}]
    binding = SchoolTranscription(tmp_path, lambda: ROWS, client_factory=lambda rows: client, wait_seconds=0)
    path = audio(tmp_path)
    with patch.object(Path, "mkdir", side_effect=OSError):
        with pytest.raises(ASRError, match="保留在内存"):
            binding.transcribe(path)
    client.records.return_value = [{"id": TASK, "dealMark": 2, "originalText": "恢复"}]
    assert binding.transcribe(path)["text"] == "恢复"
    assert client.upload.call_count == 1


def test_old_settings_keep_recording_authorization(tmp_path):
    from sjtu_learning_assistant.local_settings import SettingsStore, LocalSettings
    store = SettingsStore(tmp_path / "settings.json")
    old = LocalSettings(recording_asr_enabled=True, recording_asr_paused=False, asr_key_saved=True).to_dict()
    old.pop("asr_provider")
    store.path.write_text(json.dumps(old))
    restored = store.load()
    assert restored.asr_provider == "siliconflow"
    assert restored.recording_asr_enabled and not restored.recording_asr_paused
    assert restored.asr_key_saved
    next_settings = store.update({"asr_provider": "sjtu"})
    assert next_settings.asr_endpoint == restored.asr_endpoint
    assert next_settings.asr_model == restored.asr_model
    assert next_settings.recording_asr_enabled


def test_bridge_provider_whitelist_and_service_route(tmp_path):
    from desktop_app import DesktopBridge
    from sjtu_learning_assistant.dashboard_service import DashboardService
    fake = Mock()
    bridge = DesktopBridge(fake)
    fake.update_settings.return_value = {"asr_provider": "sjtu"}
    assert bridge.invoke("settings_update", {"asr_provider": "sjtu"})["ok"]
    fake.update_settings.assert_called_once_with({"asr_provider": "sjtu"})
    dashboard = object.__new__(DashboardService)
    dashboard._sjtu_transcriber = Mock()
    dashboard._sjtu_transcriber.transcribe.return_value = {"text": "校内识别"}
    with patch("sjtu_learning_assistant.speech_input.transcribe_path") as old:
        assert dashboard._transcribe_input_path(tmp_path / "audio.m4a", SimpleNamespace(asr_provider="sjtu"))["text"] == "校内识别"
        old.assert_not_called()
        dashboard._transcribe_input_path(tmp_path / "audio.m4a", SimpleNamespace(asr_provider="siliconflow"))
        old.assert_called_once()
