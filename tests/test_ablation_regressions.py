"""审查缺陷的隔离回归；只使用合成数据与假传输。"""
import json
import subprocess
import sys
import threading
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant import asr_service
from sjtu_learning_assistant.asr_service import ASRError
from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.jaccount import JAccountService
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.transcript_pipeline import TranscriptPipelineCancelled
from sjtu_learning_assistant.transcript_service import AIContext, TranscriptService


class MemoryStore:
    def __init__(self):
        self.values = {}

    def get_password(self, service, account):
        return self.values.get((service, account))

    def set_password(self, service, account, value):
        self.values[service, account] = value


def test_transaction_reentry_uses_one_file_lock_and_releases_after_exception(tmp_path):
    service = JAccountService(tmp_path, store=MemoryStore())
    acquired = []

    @contextmanager
    def file_lock(fd):
        acquired.append(fd)
        yield

    try:
        with patch('sjtu_learning_assistant.jaccount.exclusive_file_lock', file_lock):
            with pytest.raises(ValueError):
                with service._transaction():
                    with service._transaction():
                        raise ValueError('synthetic')
            assert not service._transaction_active
            with service._transaction():
                pass
        assert len(acquired) == 2
    finally:
        service.client.close()


def test_transaction_reentry_does_not_bypass_other_threads(tmp_path):
    service = JAccountService(tmp_path, store=MemoryStore())
    started = threading.Event()
    entered = threading.Event()

    def other():
        started.set()
        with service._transaction():
            entered.set()

    worker = threading.Thread(target=other, daemon=True)
    try:
        with service._transaction():
            worker.start()
            assert started.wait(2)
            assert not entered.wait(.05)
            with service._transaction():
                assert not entered.is_set()
        worker.join(2)
        assert entered.is_set() and not worker.is_alive()
    finally:
        service.client.close()


def test_existing_basic_token_real_query_chain_returns_without_deadlock(tmp_path):
    # Child deadline protects the suite if a nested OS lock regresses.
    script = r'''
import json, sys
from pathlib import Path
import httpx
from sjtu_learning_assistant.jaccount import JAccountService
from sjtu_learning_assistant.campus_sso import CampusSSOService
from sjtu_learning_assistant.official_campus_queries import OfficialCampusQueries
class Store:
    def __init__(self): self.values = {}
    def get_password(self,s,a): return self.values.get((s,a))
    def set_password(self,s,a,v): self.values[s,a] = v
calls=[]
def respond(request):
    calls.append(str(request.url))
    return httpx.Response(200,json={'errno':0,'entities':[{'name':'synthetic'}]})
with httpx.Client(transport=httpx.MockTransport(respond)) as client:
    store=Store(); root=Path(sys.argv[1])
    oauth=JAccountService(root,store=store,client=client,clock=lambda:1000)
    campus=CampusSSOService(root,store=store,client=client,clock=lambda:1000)
    oauth._write({'version':1,'client_id':'synthetic','client_secret':'synthetic',
        'redirect_uri':'https://example.invalid/callback','requested_scopes':['basic'],
        'user_token':{'access_token':'synthetic-basic','refresh_token':'synthetic-refresh',
        'expires_at':5000,'scopes':['basic']}})
    campus._write({'version':2,'generation':1,'cookies':{'JAAuthCookie':'synthetic-cookie'}})
    result=OfficialCampusQueries(oauth=oauth,campus=campus,client=client).query({'capability':'profile','refresh':True})
    assert calls and result['state']=='verified_data', result
    print('basic-query-passed')
'''
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert 'basic-query-passed' in result.stdout


def test_closed_dashboard_does_not_create_transcript_worker(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'app.db'))
    bootstrap_sqlite(engine)
    service = DashboardService(engine, archive_root=tmp_path / 'archive',
                               settings_store=SettingsStore(tmp_path / 'settings.json'),
                               local_projects_path=tmp_path / 'projects.json')
    try:
        service.close()
        with patch('sjtu_learning_assistant.dashboard_service.TranscriptService') as factory:
            with pytest.raises(DashboardError, match='关闭'):
                service._transcript_service()
            factory.assert_not_called()
    finally:
        service.close()
        engine.dispose()


@pytest.mark.parametrize('after_stop', ['control', 'chunk', 'cleaned', 'return'])
def test_inflight_transcript_close_blocks_new_work_and_preserves_checkpoint(tmp_path, after_stop):
    entered = threading.Event()
    release = threading.Event()
    stopped = threading.Event()
    client = Mock()
    worker_errors = []

    class Pipeline:
        def run(self, raw, ai_client, **options):
            ai_client.chat_completion([])
            options['on_cleaned']('# before shutdown\n')
            entered.set()
            assert release.wait(8)
            assert stopped.is_set()
            if after_stop == 'control':
                assert options['should_cancel']()
                if options['should_cancel']():
                    raise TranscriptPipelineCancelled()
                ai_client.chat_completion([])
            elif after_stop == 'chunk':
                options['on_chunk'](0, {'synthetic': True})
            elif after_stop == 'cleaned':
                options['on_cleaned']('# late checkpoint\n')
            return SimpleNamespace(cues=[], summary={}, summary_markdown='# late summary',
                                   partial_warnings=[])

    with patch('sjtu_learning_assistant.transcript_service._process_start_marker', return_value='synthetic-process'):
        service = TranscriptService(tmp_path / 'transcripts', memory_root=tmp_path / 'memory',
            subtitle_fetcher=lambda _: {'status':'ready', 'vtt':'WEBVTT\n\n00:00:00.000 --> 00:00:02.000\n合成字幕\n'},
            ai_context_provider=lambda: AIContext(client, 'synthetic', 'synthetic-endpoint', True),
            pipeline=Pipeline(), enable_phase1=False, autostart_worker=False, sleeper=lambda _: None)
        batch = service.start_batch(course_id='12', course_name='合成课程',
            videos=[{'source_id':'sjtu-video:12:99', 'title':'合成录播'}])

        def run():
            try:
                service.run_pending()
            except BaseException as error:
                worker_errors.append(error)

        worker = threading.Thread(target=run, daemon=True)
        service._thread = worker
        worker.start()
        try:
            assert entered.wait(4)
            service.close()
            stopped.set()
            release.set()
            worker.join(4)
            assert not worker.is_alive() and not worker_errors
            assert client.chat_completion.call_count == 1
            checkpoints = list((tmp_path / 'transcripts').glob('videos/*/cleaned.md'))
            assert len(checkpoints) == 1 and checkpoints[0].read_text() == '# before shutdown\n'
            assert not list((tmp_path / 'transcripts').glob('videos/*/chunks/*.json'))
            assert not list((tmp_path / 'transcripts').glob('videos/*/summary.json'))
            job = service.get_batch(batch['id'])['jobs'][0]
            assert job['status'] == 'cancelled'
            manifest = json.loads(checkpoints[0].with_name('manifest.json').read_text())
            assert manifest['status'] == 'partial' and manifest['stage'] == 'paused'
        finally:
            release.set()
            worker.join(4)
            service.close()


def test_windows_conversion_uses_frozen_bundled_ffmpeg(tmp_path, monkeypatch):
    binary = tmp_path / 'ffmpeg/bin/ffmpeg.exe'
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b'synthetic-executable')
    binary.chmod(0o700)
    destination = tmp_path / 'decoded.wav'
    monkeypatch.setattr(asr_service.sys, 'platform', 'win32')
    monkeypatch.setattr(asr_service.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(asr_service.sys, '_MEIPASS', str(tmp_path), raising=False)

    def convert(command, **kwargs):
        assert command[0] == str(binary)
        assert command[command.index('-ar') + 1] == '16000'
        assert command[command.index('-ac') + 1] == '1'
        assert 'pcm_s16le' in command
        destination.write_bytes(b'RIFF-synthetic-wav')
        return SimpleNamespace(returncode=0)

    with patch.object(asr_service.subprocess, 'run', side_effect=convert) as execute:
        asr_service._convert_to_wav(tmp_path / 'large.mp3', destination)
    assert execute.call_count == 1


@pytest.mark.parametrize('failure', ['missing', 'returncode', 'timeout'])
def test_windows_conversion_fails_once_without_upload(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(asr_service.sys, 'platform', 'win32')
    with patch('sjtu_learning_assistant.media_features._ffmpeg_executable',
               return_value=None if failure == 'missing' else 'synthetic-ffmpeg'), \
         patch.object(asr_service.subprocess, 'run',
            side_effect=subprocess.TimeoutExpired('synthetic', 600) if failure == 'timeout' else None,
            return_value=SimpleNamespace(returncode=1)) as execute:
        with pytest.raises(ASRError):
            asr_service._convert_to_wav(tmp_path / 'large.mp3', tmp_path / 'decoded.wav')
        assert execute.call_count == (0 if failure == 'missing' else 1)


def test_macos_conversion_retains_afconvert(tmp_path, monkeypatch):
    monkeypatch.setattr(asr_service.sys, 'platform', 'darwin')
    destination = tmp_path / 'decoded.wav'
    def convert(command, **kwargs):
        assert command[0] == '/usr/bin/afconvert'
        destination.write_bytes(b'synthetic-wav')
        return SimpleNamespace(returncode=0)
    with patch.object(asr_service.subprocess, 'run', side_effect=convert):
        asr_service._convert_to_wav(tmp_path / 'large.mp3', destination)
