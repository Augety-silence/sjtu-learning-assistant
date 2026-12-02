"""交大文件转写：本机会话认证、单次上传、按任务ID查询原始文字。"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
import wave
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from .asr_service import ASRError, MAX_AUDIO_BYTES, SUPPORTED_AUDIO, _open_audio_file

BASE = 'https://translate.sjtu.edu.cn'
AUTH_HOSTS = frozenset({'translate.sjtu.edu.cn', 'jaccount.sjtu.edu.cn'})
COOKIE_DOMAINS = AUTH_HOSTS | {'sjtu.edu.cn'}


def identity(rows):
    selected = [(r.get('domain'), r.get('name'), r.get('value')) for r in rows
                if r.get('name') == 'JAAuthCookie' and r.get('domain', '').lstrip('.') in COOKIE_DOMAINS]
    if not selected:
        selected = [(r.get('domain'), r.get('name'), r.get('value')) for r in rows
                    if r.get('domain', '').lstrip('.') == 'translate.sjtu.edu.cn']
    if not selected:
        raise ASRError('请在语音配置中登录交大转录，再使用语音输入。')
    return hashlib.sha256(json.dumps(sorted(selected)).encode()).hexdigest()


class TranscriptionClient:
    def __init__(self, rows, *, transport=None):
        jar = httpx.Cookies()
        for row in rows:
            if (isinstance(row, dict) and row.get('domain', '').lstrip('.') in COOKIE_DOMAINS
                    and all(isinstance(row.get(k), str) for k in ('name', 'value', 'path'))):
                jar.set(row['name'], row['value'], domain=row['domain'], path=row['path'])
        self.http = httpx.Client(cookies=jar, transport=transport, follow_redirects=False,
                                 trust_env=False, timeout=httpx.Timeout(30, connect=10))

    def close(self):
        self.http.close()

    def _get_page(self):
        url = BASE + '/ai/ui/transcribe'
        for _ in range(12):
            parts = urlsplit(url)
            if (parts.scheme != 'https' or parts.hostname not in AUTH_HOSTS or
                    parts.port not in (None, 443) or parts.username or parts.password):
                raise ASRError('交大转录认证跳转无法完成，请在应用右侧重新登录。')
            response = self.http.get(url)
            if response.status_code in (301, 302, 303, 307, 308):
                url = urljoin(url, response.headers.get('location', ''))
                continue
            if response.status_code != 200:
                raise ASRError('交大转录登录未完成，请在应用右侧重新登录。')
            return
        raise ASRError('交大转录认证跳转过多，请在官方页面完成登录。')

    @staticmethod
    def _json(response):
        if response.status_code in (401, 403):
            raise ASRError('交大转录登录已失效，请重新登录。已创建的任务保留，不会重复上传。')
        if response.status_code != 200:
            raise ASRError(f'交大转录请求失败（HTTP {response.status_code}），未自动重试。')
        try:
            data = response.json()
        except ValueError:
            raise ASRError('交大转录返回格式无效，请重新登录或稍后重试。') from None
        if not isinstance(data, dict) or str(data.get('errno')) != '0':
            raise ASRError('交大转录服务返回业务错误，未自动重试。')
        return data.get('data')

    def records(self):
        result = self._json(self.http.get(BASE + '/ai/file/audioVideo/list'))
        if not isinstance(result, list):
            raise ASRError('交大转录任务列表格式无效。')
        return result

    def connect(self):
        response = self.http.get(BASE + '/ai/file/audioVideo/list')
        if response.status_code == 401:
            self._get_page()
            return self.records()
        result = self._json(response)
        if not isinstance(result, list):
            raise ASRError('交大转录任务列表格式无效。')
        return result

    def upload(self, audio, suffix):
        # 上传仅一次。网络结果不确定时交给用户核对，不发送第二次POST。
        response = self.http.post(BASE + '/ai/file/audioVideo/upload',
                                  files={'file': ('audio' + suffix, audio, 'application/octet-stream')})
        result = self._json(response)
        match = re.fullmatch(r'([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})\.[a-zA-Z0-9]+', result) if isinstance(result, str) else None
        if not match:
            raise ASRError('交大转录未返回有效任务ID，请先核对官方任务列表，避免重复上传。')
        return str(uuid.UUID(match[1]))


class SchoolTranscription:
    """文件摘要和任务ID可跨重启恢复；不持久化Cookie或音频文字。"""
    def __init__(self, root, snapshot, *, client_factory=TranscriptionClient,
                 clock=time.time, sleep=time.sleep, wait_seconds=180, poll_seconds=5):
        self.path = Path(root) / 'run' / 'sjtu-transcription-tasks.json'
        self.snapshot, self.client_factory = snapshot, client_factory
        self.clock, self.sleep = clock, sleep
        self.wait_seconds, self.poll_seconds = wait_seconds, poll_seconds
        self.lock = threading.Lock()
        self.generation = 0
        self.closed = False
        self.jobs_cache = {}
        self.jobs_persisted = True

    def reset(self):
        self.generation += 1

    def close(self):
        self.closed = True
        self.reset()

    def _check(self, generation):
        if self.closed or self.generation != generation:
            raise ASRError('交大转录已取消或登录数据改变，未返回文字。')

    def probe(self):
        client = None
        try:
            rows = self.snapshot()
            identity(rows)
            client = self.client_factory(rows)
            client.connect()
            return {'provider': 'sjtu', 'connected': True, 'message': '交大转录已连接，无需语音密钥。'}
        except (ASRError, httpx.HTTPError):
            return {'provider': 'sjtu', 'connected': False, 'message': '请在应用右侧登录交大转录，然后重新检查连接。'}
        finally:
            if client is not None:
                client.close()

    def _jobs(self):
        try:
            data = json.loads(self.path.read_text())
            self.jobs_cache.update({k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)
                    and isinstance(v.get('created'), (int, float))
                    and 0 <= self.clock() - v['created'] < 24 * 3600
                    and isinstance(v.get('id'), str) and re.fullmatch(r'[0-9a-f-]{36}', v['id'])})
        except (OSError, ValueError, AttributeError):
            pass
        self.jobs_cache = {k: v for k, v in self.jobs_cache.items() if 0 <= self.clock() - v['created'] < 24 * 3600}
        return dict(self.jobs_cache)

    def _save(self, jobs):
        self.jobs_cache = dict(sorted(jobs.items(), key=lambda item: item[1]['created'])[-32:])
        self.jobs_persisted = False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix('.tmp')
            # 写入前限制权限，任务缓存不包含Cookie、原音频或识别文字。
            import os
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as stream:
                json.dump(self.jobs_cache, stream)
            temporary.chmod(0o600)
            temporary.replace(self.path)
            self.jobs_persisted = True
        except OSError:
            # 上传已成功时仍继续查此ID，磁盘失败不能引起再次POST。
            pass

    def transcribe(self, path):
        path = Path(path)
        if path.suffix.lower() not in SUPPORTED_AUDIO:
            raise ASRError('请选择 WAV、M4A、MP3 等受支持的音频文件。')
        if not self.lock.acquire(blocking=False):
            raise ASRError('交大转录正在识别其他音频，请等待完成。')
        client = None
        try:
            generation = self.generation
            self._check(generation)
            with _open_audio_file(path) as audio:
                digest = hashlib.sha256()
                size = 0
                while chunk := audio.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_AUDIO_BYTES:
                        raise ASRError('单次交大转录音频不能超过50 MiB。')
                    digest.update(chunk)
                if not size:
                    raise ASRError('录音为空，请重新录制。')
                audio.seek(0)
                if path.suffix.lower() == '.wav':
                    try:
                        with wave.open(audio, 'rb') as wav:
                            if not 0 < wav.getnframes() / wav.getframerate() <= 3600:
                                raise ASRError('音频时长须在0到1小时之间。')
                    except (wave.Error, EOFError, ZeroDivisionError):
                        raise ASRError('WAV音频格式无效。') from None
                    audio.seek(0)
                rows = self.snapshot()
                account = identity(rows)
                client = self.client_factory(rows)
                client.connect()
                self._check(generation)
                if identity(self.snapshot()) != account:
                    raise ASRError('登录账户已改变，未上传音频，请重新尝试。')
                jobs = self._jobs()
                key = hashlib.sha256((account + digest.hexdigest()).encode()).hexdigest()
                task = jobs.get(key)
                if not task:
                    task = {'id': client.upload(audio, path.suffix.lower()), 'created': self.clock()}
                    jobs[key] = task
                    self._save(jobs)
            deadline = self.clock() + self.wait_seconds
            while True:
                self._check(generation)
                record = next((r for r in client.records() if isinstance(r, dict) and r.get('id') == task['id']), None)
                if record:
                    state = str(record.get('dealMark'))
                    text = record.get('originalText')
                    if state == '3' or isinstance(text, str) and text.strip() == '转录失败':
                        raise ASRError('交大转录任务失败，请查看官方任务列表。')
                    if state == '2':
                        if not isinstance(text, str) or not text.strip() or len(text) > 1_000_000:
                            raise ASRError('交大转录完成，但未返回有效的原始文字。')
                        if identity(self.snapshot()) != account:
                            raise ASRError('登录账户已改变，未将识别文字写入草稿。')
                        self._check(generation)
                        return {'ok': True, 'provider': 'sjtu', 'model': '交大转录', 'text': text.strip(), 'task_id': task['id']}
                    if state not in {'0', '1'}:
                        raise ASRError('交大转录任务状态无法识别。')
                if self.clock() >= deadline:
                    if not self.jobs_persisted:
                        raise ASRError('交大转录仍在处理中。本次任务保留在内存，可重选音频继续查询；重启前请在官方任务列表核对，任务缓存未能写入。')
                    raise ASRError('交大转录仍在处理中，任务ID已保留。稍后选择同一音频可继续查询，不会重复上传。')
                self.sleep(self.poll_seconds)
        except httpx.HTTPError:
            raise ASRError('交大转录网络请求未完成，未自动重传。请先核对官方任务列表。') from None
        finally:
            if client is not None:
                client.close()
            self.lock.release()
