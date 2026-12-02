from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import base64
import os
import tempfile
import pytest
from sjtu_learning_assistant.speech_input import NativeDictation, transcribe_upload
from sjtu_learning_assistant.asr_service import ASRError


def test_cancel_removes_audio_without_provider_call():
    paths = []
    recorder = Mock()
    def factory(path):
        paths.append(path); path.write_bytes(b'synthetic'); return recorder
    capture = NativeDictation(factory)
    current = capture.start()
    with patch('sjtu_learning_assistant.speech_input.transcribe_path') as transcribe:
        capture.cancel(current['recording_id'])
    assert not paths[0].parent.exists()
    recorder.stop.assert_called_once()
    transcribe.assert_not_called()


def test_failure_removes_audio_and_allows_new_recording():
    paths = []
    def factory(path):
        paths.append(path); path.write_bytes(b'synthetic'); return Mock()
    capture = NativeDictation(factory)
    current = capture.start()
    with patch('sjtu_learning_assistant.speech_input.transcribe_path', side_effect=ASRError('HTTP 402')):
        with pytest.raises(ASRError): capture.finish(current['recording_id'], SimpleNamespace())
    assert not paths[0].parent.exists()
    capture.cancel(capture.start()['recording_id'])


def test_stale_id_does_not_stop_active_recording():
    recorder = Mock()
    capture = NativeDictation(lambda path: recorder)
    current = capture.start()
    with pytest.raises(ASRError): capture.cancel('stale')
    recorder.stop.assert_not_called()
    capture.cancel(current['recording_id'])


@pytest.mark.parametrize('payload,mime', [('not-base64', 'audio/wav'), ('', 'audio/wav'), ('YQ==', 'text/xml')])
def test_upload_validation_precedes_provider(payload, mime):
    with patch('sjtu_learning_assistant.speech_input.transcribe_path') as transcribe:
        with pytest.raises(ASRError): transcribe_upload(payload, mime, SimpleNamespace())
    transcribe.assert_not_called()


def test_uploaded_audio_isolated_and_removed_on_success():
    paths=[]
    def run(path, settings):
        paths.append(path)
        assert path.read_bytes() == b'synthetic'
        assert path.parent.name.startswith("sjtu-dictation-")
        assert path.parent.parent.resolve() == Path(tempfile.gettempdir()).resolve()
        # Windows权限由ACL管理；POSIX权限位只在支持的平台验证。
        if os.name != "nt":
            assert path.stat().st_mode & 0o077 == 0
            assert path.parent.stat().st_mode & 0o077 == 0
        return {'text':'合成识别文字'}
    with patch('sjtu_learning_assistant.speech_input.transcribe_path',side_effect=run):
        assert transcribe_upload(base64.b64encode(b'synthetic').decode(), 'audio/mp4', SimpleNamespace())['text'] == '合成识别文字'
    assert not paths[0].parent.exists()


def test_bridge_rejects_arbitrary_audio_paths_and_invalid_actions():
    from desktop_app import DesktopBridge
    fake=Mock();bridge=DesktopBridge(fake)
    for payload in ({'action':'upload','path':'/private/audio.wav'}, {'action':'start','recording_id':'x'}, {'action':'unknown'}, {'action':'cancel'}):
        assert not bridge.invoke('speech_input',payload)['ok']
    fake.speech_input.assert_not_called()


def test_school_callback_for_native_and_upload():
    callback = Mock(return_value={"text": "交大返回文字"})
    settings = SimpleNamespace(asr_provider="sjtu", asr_key_saved=False)
    recorder = Mock()
    capture = NativeDictation(lambda path: recorder)
    current = capture.start()
    result = capture.finish(current['recording_id'], settings, transcriber=callback)
    assert result['text'] == "交大返回文字"
    assert transcribe_upload(base64.b64encode(b'synthetic').decode(), 'audio/mp4', settings, transcriber=callback)['text'] == "交大返回文字"
    assert callback.call_count == 2
    assert all(call.args[1] is settings for call in callback.call_args_list)
