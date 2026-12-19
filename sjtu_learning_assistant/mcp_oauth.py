"""MCP SDK 授权、受限本机回调和资源绑定的加密凭据。"""
from __future__ import annotations
import asyncio
import hashlib
import json
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

CALLBACK_URI = 'http://127.0.0.1:48653/callback'
CLIENT_METADATA_URL = 'https://augety.top/sjtu-learning-assistant/skill-market/oauth-client.json'
_JOBS = {}
_LOCK = threading.RLock()

class OAuthError(RuntimeError):
    pass

def _account(path, url):
    return hashlib.sha256((str(Path(path).resolve()) + '\0' + url).encode()).hexdigest()

def save_binding(path, identity, url):
    from .external_mcp import LOCK, write_json
    file = Path(path).with_suffix('.oauth.json')
    with LOCK:
        try: rows = json.loads(file.read_text())
        except FileNotFoundError: rows = {}
        if not isinstance(rows, dict): raise OAuthError('MCP 授权配置无法读取。')
        rows[identity] = {'url': url}
        write_json(file, rows)

def _binding(path, url):
    file = Path(path).with_suffix('.oauth.json')
    try: rows = json.loads(file.read_text())
    except FileNotFoundError: return False
    if not isinstance(rows, dict): raise OAuthError('MCP 授权配置无法读取。')
    return any(isinstance(row, dict) and row.get('url') == url for row in rows.values())

class KeychainStorage:
    def __init__(self, path, url, backend=None, cancelled=None):
        from .unified_keychain import unified_backend, MCP_SERVICE
        self.backend = backend or unified_backend()
        self.service, self.account = MCP_SERVICE, 'oauth-' + _account(path, url)
        self.cancelled = cancelled

    def _get(self, key, model):
        try:
            raw = self.backend.get_password(self.service, self.account + '-' + key)
            return model.model_validate_json(raw) if raw else None
        except Exception: raise OAuthError('无法读取本机 MCP 授权，请重新登录。') from None

    def _set(self, key, value):
        if self.cancelled is not None and self.cancelled.is_set(): raise OAuthError('登录已取消。')
        try: self.backend.set_password(self.service, self.account + '-' + key, value.model_dump_json())
        except Exception: raise OAuthError('MCP 授权未保存，请检查本机加密配置存储。') from None

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken
        return self._get('tokens', OAuthToken)

    async def set_tokens(self, tokens): self._set('tokens', tokens)

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull
        return self._get('client', OAuthClientInformationFull)

    async def set_client_info(self, client_info): self._set('client', client_info)

def _metadata(secret=False):
    from mcp.shared.auth import OAuthClientMetadata
    return OAuthClientMetadata(client_name='SJTU Learning Assistant', redirect_uris=[CALLBACK_URI],
        grant_types=['authorization_code', 'refresh_token'], response_types=['code'],
        token_endpoint_auth_method='client_secret_post' if secret else 'none')

def save_client_registration(path, url, client_id, client_secret=None):
    if not isinstance(client_id, str) or not client_id or len(client_id) > 4096:
        raise OAuthError('请按官方说明填写 OAuth 客户端 ID。')
    if client_secret and (not isinstance(client_secret, str) or len(client_secret) > 4096):
        raise OAuthError('OAuth 客户端密钥无效。')
    from mcp.shared.auth import OAuthClientInformationFull
    info = OAuthClientInformationFull(**_metadata(bool(client_secret)).model_dump(),
        client_id=client_id, client_secret=client_secret or None)
    asyncio.run(KeychainStorage(path, url).set_client_info(info))

class LoopbackCallback:
    def __init__(self, cancelled, timeout=300):
        self.cancelled, self.timeout = cancelled, timeout
        self.expected_state = None
        self.result = None
        self.error = None
        self.event = threading.Event()
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *arguments): pass
            def do_GET(self):
                parsed = urlparse(self.path)
                try: query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
                except ValueError: query = {}
                state = query.get('state', [])
                valid = bool(parsed.path == '/callback' and not owner.cancelled.is_set()
                    and len(state) == 1 and owner.expected_state and secrets.compare_digest(state[0], owner.expected_state))
                if not valid:
                    self.send_response(400); self.end_headers(); self.wfile.write(b'Invalid authorization callback.'); return
                if query.get('error'):
                    owner.error = '第三方服务未完成授权，请重试或取消。'
                elif len(query.get('code', [])) == 1 and query['code'][0]:
                    owner.result = (query['code'][0], state[0])
                else:
                    self.send_response(400); self.end_headers(); return
                owner.event.set()
                self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.end_headers()
                self.wfile.write('<!doctype html><meta charset="utf-8"><title>SJTU 学习助手</title><p>授权回调已收到，请返回 SJTU 学习助手查看连接结果。</p>'.encode())
        try: self.server = ThreadingHTTPServer(('127.0.0.1', 48653), Handler)
        except OSError: raise OAuthError('登录回调端口正在使用，请关闭其他登录流程后重试。') from None
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    async def redirect(self, url):
        if self.cancelled.is_set(): raise OAuthError('登录已取消。')
        parsed = urlparse(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
            raise OAuthError('第三方授权页面必须使用 HTTPS。')
        states = parse_qs(parsed.query).get('state', [])
        if len(states) != 1 or not states[0]: raise OAuthError('第三方授权缺少有效状态，请重试。')
        self.expected_state = states[0]
        if not webbrowser.open(url, new=2): raise OAuthError('浏览器未打开，请检查默认浏览器后重试。')

    async def callback(self):
        deadline = time.monotonic() + self.timeout
        while not self.event.is_set():
            if self.cancelled.is_set(): raise OAuthError('登录已取消。')
            if time.monotonic() >= deadline: raise OAuthError('登录已超时，请重新发起。')
            await asyncio.sleep(0.1)
        if self.error: raise OAuthError(self.error)
        return self.result

    def close(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=2)

async def _noninteractive(*arguments):
    from .external_mcp import MCPClientError
    raise MCPClientError('MCP 授权已过期或缺失，请在应用内重新登录。')

def provider_for(path, url, interactive=None):
    if not _binding(path, url): return None
    import inspect
    from mcp.client.auth import OAuthClientProvider
    optional = {'client_metadata_url': CLIENT_METADATA_URL} if 'client_metadata_url' in inspect.signature(OAuthClientProvider).parameters else {}
    return OAuthClientProvider(server_url=url, client_metadata=_metadata(), storage=KeychainStorage(path, url, cancelled=interactive.cancelled if interactive else None),
        redirect_handler=interactive.redirect if interactive else _noninteractive,
        callback_handler=interactive.callback if interactive else _noninteractive,
        timeout=300, **optional)

def _state(job):
    return {'jobId': job['id'], 'serviceId': job['serviceId'], 'status': job['status'], 'message': job.get('message', '')}

def start_login(manager, identity, client_id=None, client_secret=None):
    row = manager.load().get(identity)
    if not row or row['config'].get('type') not in ('streamable-http', 'sse'):
        raise OAuthError('请选择支持远程 OAuth 的 MCP 服务。')
    url = row['config'].get('url')
    if not _binding(manager.path, url): raise OAuthError('此服务没有启用市场 OAuth 接入。')
    if client_id is not None and (not isinstance(client_id, str) or len(client_id) > 4096): raise OAuthError('客户端标识无效。')
    if client_secret and (not isinstance(client_secret, str) or len(client_secret) > 4096): raise OAuthError('客户端配置无效。')
    with _LOCK:
        if any(job['status'] == 'waiting_login' for job in _JOBS.values()): raise OAuthError('另一个登录流程正在进行，请完成或取消后重试。')
        if len(_JOBS) >= 16: _JOBS.pop(next(iter(_JOBS)))
        job = {'id': uuid4().hex, 'serviceId': identity, 'status': 'waiting_login', 'cancelled': threading.Event()}
        _JOBS[job['id']] = job
    def work():
        callback = None
        try:
            callback = LoopbackCallback(job['cancelled'])
            async def authorize():
                from mcp.shared.auth import OAuthClientInformationFull
                from mcp import ClientSession
                from mcp.client.streamable_http import streamablehttp_client
                from mcp.client.sse import sse_client
                provider = provider_for(manager.path, url, callback)
                if client_id:
                    metadata = _metadata(bool(client_secret))
                    await provider.context.storage.set_client_info(OAuthClientInformationFull(
                        **metadata.model_dump(), client_id=client_id, client_secret=client_secret or None))
                config = manager._request_config(row['config'])
                context = (sse_client(url, headers=config.get('headers', {}), auth=provider)
                    if config['type'] == 'sse' else streamablehttp_client(url, headers=config.get('headers', {}), auth=provider))
                async with context as streams:
                    async with ClientSession(streams[0], streams[1]) as session: await session.initialize()
            asyncio.run(asyncio.wait_for(authorize(), timeout=310))
            if job['cancelled'].is_set(): raise OAuthError('登录已取消。')
            try: manager.connect(identity)
            except Exception:
                job.update(status='authorized', message='授权完成。工具发现未完成，请在 MCP 页面重试连接并选择工具。')
            else:
                if job['cancelled'].is_set(): raise OAuthError('登录已取消。')
                job.update(status='connected', message='已登录并连接服务。')
        except OAuthError as exc: job.update(status='cancelled' if job['cancelled'].is_set() else 'failed', message=str(exc))
        except Exception: job.update(status='cancelled' if job['cancelled'].is_set() else 'failed', message='登录未完成。请核对服务网络、账号权限与客户端注册要求后重试。')
        finally:
            if callback: callback.close()
    threading.Thread(target=work, daemon=True).start()
    return _state(job)

def login_status(job_id):
    with _LOCK: job = _JOBS.get(job_id)
    if not job: raise OAuthError('登录流程不存在或已过期。')
    return _state(job)

def cancel_login(job_id):
    with _LOCK: job = _JOBS.get(job_id)
    if not job: raise OAuthError('登录流程不存在或已过期。')
    job['cancelled'].set()
    job.update(status='cancelled', message='登录已取消。')
    return _state(job)
