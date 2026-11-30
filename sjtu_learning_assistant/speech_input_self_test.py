"""用户发起的真机短语音验收；不改配置，不保存音频或转写正文。"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .dashboard_service import DashboardService, DashboardError
from .local_settings import SettingsStore

PHRASE = "Learning assistant speech input test."


class ProbeService:
    speech_input = DashboardService.speech_input

    def __init__(self, settings):
        self.settings = settings
        self._client_lock = threading.RLock()

    def _effective_settings(self):
        return self.settings


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--microphone', action='store_true')
    args = parser.parse_args(argv)
    if sys.platform != 'darwin' or not args.output.is_absolute():
        return 2
    descriptor = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    report = dict(ok=False, frozen_app=bool(getattr(sys, 'frozen', False)), microphone_requested=args.microphone)
    from AppKit import NSApplication
    from PyObjCTools import AppHelper
    NSApplication.sharedApplication()

    def run():
        stage = 'saved_configuration'
        service = ProbeService(SettingsStore().load())
        try:
            from desktop_app import DesktopBridge
            bridge = DesktopBridge(service)

            def invoke(payload):
                response = bridge.invoke('speech_input', payload)
                if not response['ok']:
                    raise DashboardError(response['error']['message'])
                return response['data']

            stage = 'synthetic_audio_upload'
            with tempfile.TemporaryDirectory(prefix='sjtu-speech-probe-') as directory:
                audio = Path(directory) / 'sample.wav'
                subprocess.run(['/usr/bin/say', '--data-format=LEI16@16000', '-o', str(audio), PHRASE], check=True, capture_output=True, timeout=15)
                started = time.monotonic()
                result = invoke(dict(action='upload', content_base64=base64.b64encode(audio.read_bytes()).decode(), mime_type='audio/wav'))
                report.update(synthetic_transcription=all(word in result['text'].lower() for word in ('learning', 'assistant', 'speech', 'test')), synthetic_seconds=round(time.monotonic()-started, 2))
            if args.microphone:
                from AVFoundation import AVCaptureDevice
                report['microphone_permission_before'] = int(AVCaptureDevice.authorizationStatusForMediaType_('soun'))
                stage = 'microphone_start'
                current = invoke(dict(action='start'))
                report['microphone_started'] = True
                try:
                    stage = 'microphone_capture'
                    time.sleep(.3)
                    subprocess.run(['/usr/bin/say', PHRASE], check=True, capture_output=True, timeout=10)
                    time.sleep(.5)
                    stage = 'microphone_transcription'
                    started = time.monotonic()
                    result = invoke(dict(action='finish', recording_id=current['recording_id']))
                    report.update(microphone_transcription=all(word in result['text'].lower() for word in ('learning', 'assistant', 'speech', 'test')), microphone_seconds=round(time.monotonic()-started, 2))
                finally:
                    invoke(dict(action='cancel', recording_id=current['recording_id']))
                report['microphone_permission_after'] = int(AVCaptureDevice.authorizationStatusForMediaType_('soun'))
                report['temporary_audio_removed'] = service._dictation._record is None
            report['ok'] = report['synthetic_transcription'] and (not args.microphone or report.get('microphone_transcription', False))
        except Exception as exc:
            report.update(stage=stage, exception_type=type(exc).__name__)
            if isinstance(exc, DashboardError):
                report['error'] = str(exc)
        finally:
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
            AppHelper.callAfter(AppHelper.stopEventLoop)

    threading.Thread(target=run, daemon=True).start()
    AppHelper.runConsoleEventLoop()
    return 0 if report['ok'] else 1
