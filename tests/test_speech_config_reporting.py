"""语音来源报告必须与真实分流设置一致，保留的课堂配置不替代当前来源。"""
import pytest

from sjtu_learning_assistant.local_settings import LocalSettings, SettingsStore
from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault
from sjtu_learning_assistant.system_config_changes import SystemConfigChanges, tool_schemas


def speech(guide):
    return next(item for item in guide["items"] if item["target"] == "asr")


@pytest.mark.parametrize("provider", ["sjtu", "siliconflow"])
def test_report_matches_selected_service_and_separates_classroom_config(tmp_path, provider):
    settings = LocalSettings(asr_provider=provider, asr_key_saved=True)
    service = SystemConfigChanges(tmp_path, SensitiveConfigVault(), lambda: settings, lambda *args: None)
    report = speech(service.guide())
    active = report["active_service"]
    assert active["provider"] == provider
    assert active["uses_api_key"] is (provider != "sjtu")
    assert report["classroom_recording_service"]["endpoint"] == active["endpoint"]
    assert report["classroom_recording_service"]["uses_api_key"] == active["uses_api_key"]
    if provider == "sjtu":
        assert active["provider_name"] == "交大转录"
        assert active["endpoint"] == "https://translate.sjtu.edu.cn/ai/file/audioVideo/upload"
        assert report["values"] == {"asr_provider": "sjtu"}
        assert settings.asr_endpoint == LocalSettings().asr_endpoint
    else:
        assert active["provider_name"] == "硅基流动"
        assert active["endpoint"] == settings.asr_endpoint
        assert active["model"] == settings.asr_model
    assert "asr_key_saved" not in report["values"]


def test_compatible_endpoint_is_reported_as_custom_api(tmp_path):
    settings = LocalSettings(asr_endpoint="https://speech.example.com/transcribe")
    service = SystemConfigChanges(tmp_path, SensitiveConfigVault(), lambda: settings, lambda *args: None)
    active = speech(service.guide())["active_service"]
    assert active["provider_name"] == "自定义 API"
    assert active["endpoint"] == settings.asr_endpoint


def test_query_rereads_saved_source_without_overwriting_custom_config(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    before = store.load()
    service = SystemConfigChanges(tmp_path / "proposals", SensitiveConfigVault(), store.load, lambda *args: None)
    assert speech(service.guide())["active_service"]["provider"] == "siliconflow"
    store.update({"asr_provider": "sjtu"})
    assert speech(service.guide())["active_service"]["provider"] == "sjtu"
    assert store.load().asr_endpoint == before.asr_endpoint
    assert store.load().asr_model == before.asr_model
    store.update({"asr_provider": "siliconflow"})
    assert speech(service.guide())["active_service"]["provider"] == "siliconflow"


def test_source_proposal_preserves_api_and_detects_intervening_switch(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    vault = SensitiveConfigVault()
    service = SystemConfigChanges(tmp_path / "proposals", vault, store.load,
                                  lambda target, changes, key: store.update(changes))
    proposal = service.propose("session", {"target": "asr", "changes": {"asr_provider": "sjtu"}})
    assert store.load().asr_provider == "siliconflow"
    assert service.act(proposal["proposal_id"], "session", "apply")["status"] == "applied"
    assert store.load().asr_provider == "sjtu"
    assert store.load().asr_endpoint == LocalSettings().asr_endpoint
    pending = service.propose("session", {"target": "asr", "changes": {"asr_model": "Qwen/Qwen3-ASR-1.7B"}})
    store.update({"asr_provider": "siliconflow"})
    assert service.act(pending["proposal_id"], "session", "apply")["status"] == "conflict"


def test_source_is_available_to_config_tool():
    description, _ = tool_schemas()["get_system_config"]
    assert "active_service" in description
    _, schema = tool_schemas()["propose_system_config"]
    assert "asr_provider" in schema["properties"]["changes"]["properties"]
