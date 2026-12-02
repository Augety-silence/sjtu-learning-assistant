"""Short, user-initiated dictation. Private temporary audio is removed after use."""
from __future__ import annotations
import base64
import binascii
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from uuid import uuid4
from .asr_service import ASRError, get_asr_api_key, transcribe_audio

MAX_DICTATION_BYTES = 8 * 1024 * 1024


def transcribe_upload(content_base64, mime_type, settings, *, transcriber=None):
    suffixes = {'audio/webm': '.webm', 'audio/ogg': '.ogg', 'audio/mp4': '.m4a', 'audio/wav': '.wav'}
    mime = str(mime_type).split(';')[0].strip().lower()
    if mime not in suffixes or not isinstance(content_base64, str) or len(content_base64) > (MAX_DICTATION_BYTES * 4 // 3 + 8):
        raise ASRError('录音格式不支持或超过8 MiB。')
    try:
        data = base64.b64decode(content_base64, validate=True)
    except (ValueError, binascii.Error):
        raise ASRError('录音数据格式不正确。') from None
    if not 0 < len(data) <= MAX_DICTATION_BYTES:
        raise ASRError('录音为空或超过8 MiB。')
    with tempfile.TemporaryDirectory(prefix='sjtu-dictation-') as temporary:
        path = Path(temporary) / ('dictation' + suffixes[mime])
        path.write_bytes(data)
        path.chmod(0o600)
        return (transcriber or transcribe_path)(path, settings)


def transcribe_path(path, settings):
    if not settings.asr_key_saved:
        raise ASRError('请在设置 → 账户与连接 → 语音识别中保存接口和密钥。')
    key = get_asr_api_key()
    if not key:
        raise ASRError('语音密钥不可用，请重新保存配置。')
    return transcribe_audio(path, endpoint=settings.asr_endpoint, model=settings.asr_model, api_key=key)


class NativeDictation:
    def __init__(self, recorder_factory=None):
        self._factory = recorder_factory or self._mac_recorder
        self._guard = threading.RLock()
        self._record = None
        self._processing = False

    @staticmethod
    def _mac_recorder(path):
        if sys.platform != 'darwin':
            raise ASRError('当前系统请使用浏览器麦克风或选择音频转写。')
        from AVFoundation import AVCaptureDevice, AVAudioRecorder
        from Foundation import NSURL, NSBundle
        if not NSBundle.mainBundle().objectForInfoDictionaryKey_('NSMicrophoneUsageDescription'):
            raise ASRError('当前启动方式缺少麦克风声明，请使用更新后的本地 App。')
        device = AVCaptureDevice
        authorization = device.authorizationStatusForMediaType_('soun')
        if authorization == 0:
            done = threading.Event()
            result = []
            def granted(ok):
                result.append(bool(ok)); done.set()
            device.requestAccessForMediaType_completionHandler_('soun', granted)
            if not done.wait(30) or not result or not result[0]:
                raise ASRError('麦克风权限未允许，请在系统设置 → 隐私与安全性 → 麦克风中允许学习助手。')
        elif authorization != 3:
            raise ASRError('麦克风权限被拒绝，请在系统设置中允许学习助手。')
        recorder_class = AVAudioRecorder
        options = {'AVFormatIDKey': 1819304813, 'AVSampleRateKey': 16000.0,
                   'AVNumberOfChannelsKey': 1, 'AVLinearPCMBitDepthKey': 16,
                   'AVLinearPCMIsFloatKey': False, 'AVLinearPCMIsBigEndianKey': False}
        recorder, error = recorder_class.alloc().initWithURL_settings_error_(NSURL.fileURLWithPath_(str(path)), options, None)
        if recorder is None or not recorder.prepareToRecord() or not recorder.recordForDuration_(60.0):
            raise ASRError('麦克风录音无法启动，请检查输入设备。')
        return recorder

    def start(self):
        with self._guard:
            if self._record is not None or self._processing:
                raise ASRError('已有录音或语音识别正在进行。')
            directory = Path(tempfile.mkdtemp(prefix='sjtu-dictation-'))
            path = directory / 'dictation.wav'
            try:
                recorder = self._factory(path)
            except Exception:
                shutil.rmtree(directory, ignore_errors=True)
                raise
            recording_id = uuid4().hex
            self._record = (recording_id, recorder, path)
            return {'recording_id': recording_id, 'max_seconds': 60}

    def finish(self, recording_id, settings, *, transcriber=None):
        with self._guard:
            if self._record is None or self._record[0] != recording_id:
                raise ASRError('录音已结束或标识不匹配。')
            _, recorder, path = self._record
            recorder.stop()
            self._record = None
            self._processing = True
        try:
            return (transcriber or transcribe_path)(path, settings)
        finally:
            shutil.rmtree(path.parent, ignore_errors=True)
            with self._guard:
                self._processing = False

    def cancel(self, recording_id=None):
        with self._guard:
            if self._record is None:
                return {'cancelled': True}
            if recording_id is not None and recording_id != self._record[0]:
                raise ASRError('录音标识不匹配。')
            _, recorder, path = self._record
            recorder.stop()
            self._record = None
            shutil.rmtree(path.parent, ignore_errors=True)
            return {'cancelled': True}
