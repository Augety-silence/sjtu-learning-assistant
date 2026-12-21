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


class SchoolTranscriptionRequestError(ASRError):
    """固定错误代码；不包含Cookie、音频、HTTP响应正文或账户标识。"""
    def __init__(self, message, error_code):
        super().__init__(message)
        self.error_code = error_code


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
            raise SchoolTranscriptionRequestError('交大转录登录已失效，请重新登录。已创建的任务保留，不会重复上传。', 'school_login_required')
        if response.status_code != 200:
            raise SchoolTranscriptionRequestError(f'交大转录请求失败（HTTP {response.status_code}），未自动重试。', 'school_http_error')
        try:
            data = response.json()
        except ValueError:
            raise SchoolTranscriptionRequestError('交大转录返回格式无效，请重新登录或稍后重试。', 'school_response_format') from None
        if not isinstance(data, dict) or str(data.get('errno')) != '0':
            raise SchoolTranscriptionRequestError('交大转录服务返回业务错误，未自动重试。', 'school_business_error')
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
            raise SchoolTranscriptionRequestError('交大转录未返回有效任务ID，请先核对官方任务列表，避免重复上传。', 'school_task_id_invalid')
        return str(uuid.UUID(match[1]))


class SchoolRecordingBackend:
    """录播队列的无密钥适配；调用方在POST前预约、收到UUID后立即持久化收据。

    本适配器不保存任务、不轮询阻塞、不自动重发上传；已知UUID可跨重启查询。
    缺失列表记录不证明任务丢失，未知POST没有可靠关联时始终保持未知。
    """
    def __init__(self, snapshot, *, client_factory=TranscriptionClient):
        self.snapshot, self.client_factory = snapshot, client_factory

    @staticmethod
    def _error_code(error):
        if isinstance(error, SchoolTranscriptionRequestError):
            return error.error_code
        if isinstance(error, httpx.HTTPError):
            return 'school_network_error'
        return 'school_source_error'

    def _session(self):
        try:
            rows = self.snapshot()
            scope = identity(rows)
            return rows, scope
        except ASRError:
            raise SchoolTranscriptionRequestError('交大转录需要已保存的本机学校登录会话。', 'school_login_required') from None
        except Exception:
            raise SchoolTranscriptionRequestError('交大转录本机会话暂不可读取。', 'school_session_unavailable') from None

    def identity(self):
        """只读取限定域的已保存会话，不连接平台、不请求任何密钥。"""
        _, scope = self._session()
        # account_scope仅兼容旧队列字段；该哈希代表会话，不代表稳定用户身份。
        return dict(provider='sjtu', endpoint=BASE, model='交大转录',
                    session_scope=scope, scope_kind='session', account_scope=scope)

    @staticmethod
    def _task_id(task_id):
        if not isinstance(task_id, str) or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', task_id):
            raise SchoolTranscriptionRequestError('交大转录任务ID无效。', 'school_task_id_invalid')
        return str(uuid.UUID(task_id))

    @staticmethod
    def _request_id(request_id):
        if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{8,128}', request_id):
            raise SchoolTranscriptionRequestError('交大转录请求ID无效。', 'school_request_id_invalid')
        return request_id

    def _receipt(self, receipt, task_id=None, request_id=None):
        if (not isinstance(receipt, dict)
                or set(receipt) != {'version', 'provider', 'request_id', 'task_id', 'session_scope', 'audio_sha256'}
                or type(receipt.get('version')) is not int or receipt.get('version') != 1 or receipt.get('provider') != 'sjtu'
                or not re.fullmatch(r'[0-9a-f]{64}', str(receipt.get('session_scope', '')))
                or not re.fullmatch(r'[0-9a-f]{64}', str(receipt.get('audio_sha256', '')))):
            raise SchoolTranscriptionRequestError('交大转录收据无效，未重新上传。', 'school_receipt_invalid')
        canonical = self._task_id(receipt.get('task_id'))
        request = self._request_id(receipt.get('request_id'))
        if (task_id is not None and canonical != task_id) or (request_id is not None and request != request_id):
            raise SchoolTranscriptionRequestError('交大转录收据与任务不一致，未重新上传。', 'school_receipt_mismatch')
        return canonical

    def submit(self, path, request_id, *, expected_scope=None):
        client, posted = None, False
        try:
            request_id = self._request_id(request_id)
            if expected_scope is not None and (not isinstance(expected_scope, str)
                    or not re.fullmatch(r'[0-9a-f]{64}', expected_scope)):
                raise SchoolTranscriptionRequestError('交大转录预约会话无效，未上传。', 'school_session_scope_invalid')
            path = Path(path)
            if path.suffix.lower() not in SUPPORTED_AUDIO or any(parent.is_symlink() for parent in (path, *path.parents)):
                raise SchoolTranscriptionRequestError('交大转录音频文件无效。', 'school_audio_invalid')
            with _open_audio_file(path) as audio:
                digest, size = hashlib.sha256(), 0
                while piece := audio.read(1024 * 1024):
                    size += len(piece)
                    if size > MAX_AUDIO_BYTES:
                        raise SchoolTranscriptionRequestError('交大转录音频超过50 MiB。', 'school_audio_invalid')
                    digest.update(piece)
                if not size:
                    raise SchoolTranscriptionRequestError('交大转录音频为空。', 'school_audio_invalid')
                audio.seek(0)
                if path.suffix.lower() == '.wav':
                    try:
                        with wave.open(audio, 'rb') as wav:
                            duration = wav.getnframes() / wav.getframerate()
                            if not 0 < duration <= 3600:
                                raise ValueError()
                    except (ValueError, wave.Error, EOFError, ZeroDivisionError):
                        raise SchoolTranscriptionRequestError('交大转录WAV音频格式或时长无效。', 'school_audio_invalid') from None
                    audio.seek(0)
                rows, scope = self._session()
                if expected_scope is not None and scope != expected_scope:
                    raise SchoolTranscriptionRequestError('学校登录会话与预约不一致，未上传。', 'school_session_changed')
                client = self.client_factory(rows)
                client.connect()
                current_scope = self._session()[1]
                if current_scope != scope or (expected_scope is not None and current_scope != expected_scope):
                    raise SchoolTranscriptionRequestError('学校登录会话已改变，未上传。', 'school_session_changed')
                posted = True
                task_id = self._task_id(client.upload(audio, path.suffix.lower()))
            receipt = dict(version=1, provider='sjtu', request_id=request_id,
                           task_id=task_id, session_scope=scope, audio_sha256=digest.hexdigest())
            return dict(status='submitted', task_id=task_id, receipt=receipt,
                        session_scope=scope, account_scope=scope, submitted=True)
        except Exception as error:
            return dict(status='outcome_unknown' if posted else 'failed',
                        error_code=self._error_code(error), submitted=None if posted else False)
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass  # UUID/已返回文字不能因清理客户端失败变成未知结果。

    def poll(self, task_id, receipt=None):
        client = None
        try:
            task_id = self._task_id(task_id)
            if receipt is not None:
                self._receipt(receipt, task_id=task_id)
            rows, scope = self._session()
            session_changed = receipt is not None and receipt['session_scope'] != scope
            client = self.client_factory(rows)
            records = client.connect()
            matches = [row for row in records if isinstance(row, dict) and row.get('id') == task_id]
            if len(matches) != 1:
                # 列表可能分页、尚未可见或不完整；未猜测第二页参数或断言任务丢失。
                return dict(status='pending', task_id=task_id,
                            session_changed=session_changed,
                            error_code=('school_session_changed' if session_changed else 'school_task_not_visible')
                            if not matches else 'school_task_ambiguous')
            record = matches[0]
            state, text = str(record.get('dealMark')), record.get('originalText')
            if state == '3' or isinstance(text, str) and text.strip() == '转录失败':
                return dict(status='failed', task_id=task_id, error_code='school_task_failed')
            if state == '2':
                if not isinstance(text, str) or not text.strip() or len(text) > 1_000_000:
                    return dict(status='pending', task_id=task_id, error_code='school_result_unavailable')
                if self._session()[1] != scope:
                    return dict(status='pending', task_id=task_id, error_code='school_session_changed')
                # 续登后只查询原UUID；当前平台精确返回该ID才接受，绝不继续上传新分块。
                return dict(status='completed', task_id=task_id, original_text=text.strip(),
                            session_changed=session_changed, session_scope=scope)
            return dict(status='pending', task_id=task_id,
                        **({} if state in {'0', '1'} else dict(error_code='school_task_state_unknown')))
        except Exception as error:
            code = self._error_code(error)
            return dict(status='failed' if code in {'school_task_id_invalid', 'school_receipt_invalid', 'school_receipt_mismatch'} else 'pending',
                        task_id=task_id, error_code=code)
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass

    def reconcile(self, request_id, receipt=None):
        """旧上传协议没有request_id关联字段；没有已确认收据便不能推断成功。"""
        try:
            request_id = self._request_id(request_id)
            if receipt is None:
                return dict(status='outcome_unknown', error_code='school_upload_unconfirmed')
            task_id = self._receipt(receipt, request_id=request_id)
            return self.poll(task_id, receipt=receipt)
        except Exception as error:
            return dict(status='outcome_unknown', error_code=self._error_code(error))


class NativeSchoolRecordingBackend(SchoolRecordingBackend):
    """已提交录播按原UUID走应用内同源只读接口；上传仍遵守原单次协议。"""
    def __init__(self, snapshot, reader, *, client_factory=TranscriptionClient):
        super().__init__(snapshot, client_factory=client_factory)
        self.reader = reader

    def poll(self, task_id, receipt=None):
        try:
            task_id = self._task_id(task_id)
            if receipt is not None:
                self._receipt(receipt, task_id=task_id)
            result = self.reader(task_id)
            if not isinstance(result, dict):
                return dict(status='pending', task_id=task_id, error_code='school_response_format')
            if result.get('category') == 'authentication' or result.get('status') == 'needs_login':
                return dict(status='pending', task_id=task_id, error_code='school_login_required')
            if result.get('status') == 'ready' and result.get('task_id') != task_id:
                return dict(status='pending', task_id=task_id, error_code='school_response_format')
            if result.get('status') != 'ready' or result.get('read_only') is not True:
                return dict(status='pending', task_id=task_id, error_code=(
                    'school_result_too_large' if result.get('category') == 'too_large'
                    else 'school_native_read_unavailable'))
            if result.get('task_id') != task_id:
                return dict(status='pending', task_id=task_id, error_code='school_response_format')
            records = result.get('rows')
            if not isinstance(records, list) or any(not isinstance(row, dict) or row.get('id') != task_id for row in records):
                return dict(status='pending', task_id=task_id, error_code='school_receipt_mismatch')
            if len(records) != 1:
                return dict(status='pending', task_id=task_id, error_code=(
                    'school_task_not_visible' if not records else 'school_task_ambiguous'))
            if result.get('auth_verified') is not True or result.get('verified') is not True:
                return dict(status='pending', task_id=task_id, error_code='school_native_read_unavailable')
            record = records[0]
            state, text = str(record.get('dealMark')), record.get('originalText')
            if state == '3' or isinstance(text, str) and text.strip() == '转录失败':
                return dict(status='failed', task_id=task_id, error_code='school_task_failed')
            if state == '2':
                if isinstance(text, str) and not text.strip():
                    return dict(status='pending', task_id=task_id, remote_state='completed_empty',
                                error_code='school_result_empty')
                if not isinstance(text, str) or len(text) > 1_000_000:
                    return dict(status='pending', task_id=task_id, error_code='school_result_unavailable')
                return dict(status='completed', task_id=task_id, original_text=text.strip(),
                            source='native_transcription_api', auth_verified=True)
            return dict(status='pending', task_id=task_id,
                        **({} if state in {'0', '1'} else dict(error_code='school_task_state_unknown')))
        except Exception as error:
            code = self._error_code(error)
            if getattr(error, 'category', None) == 'authentication':
                code = 'school_login_required'
            return dict(status='failed' if code in {'school_task_id_invalid', 'school_receipt_invalid', 'school_receipt_mismatch'} else 'pending',
                        task_id=task_id, error_code=code)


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
