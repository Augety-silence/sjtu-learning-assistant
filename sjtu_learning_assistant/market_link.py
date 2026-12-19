"""网站只传资源标识；本机核对固定目录后，等待用户确认配置。"""
from __future__ import annotations
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

CATALOGUE_URL = 'https://augety.top/sjtu-learning-assistant/skill-market/data/catalogue.json'
_FD = None
_HANDLER = None

class MarketLinkError(RuntimeError):
    pass

def parse_link(value):
    if not isinstance(value, str) or len(value) > 1000:
        raise MarketLinkError('市场链接无效。')
    parsed = urlparse(value)
    query = parse_qs(parsed.query, strict_parsing=True, keep_blank_values=True)
    if (parsed.scheme != 'sjtu-assistant' or parsed.netloc != 'market' or parsed.path != '/install'
            or parsed.fragment or set(query) != {'kind', 'id'} or any(len(v) != 1 for v in query.values())):
        raise MarketLinkError('市场链接只支持资源类型和标识。')
    kind, identity = query['kind'][0], query['id'][0]
    if kind not in ('mcp', 'skill') or not re.fullmatch(r'(?:mcp|skills)/[A-Za-z0-9][A-Za-z0-9._-]{0,160}', identity):
        raise MarketLinkError('资源类型或标识无效。')
    if (kind == 'mcp') != identity.startswith('mcp/'):
        raise MarketLinkError('资源类型与标识不一致。')
    return {'kind': kind, 'id': identity}

def enqueue(root, value):
    request = parse_link(value)
    folder = Path(root) / 'market-requests'
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if len(list(folder.glob('*.json'))) >= 32:
        raise MarketLinkError('待配置资源过多，请先回到应用处理。')
    file = folder / (str(time.time_ns()) + '-' + uuid4().hex + '.json')
    fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream: json.dump(request, stream)

def _claim(root):
    global _FD
    Path(root).mkdir(parents=True, exist_ok=True)
    fd = os.open(Path(root) / 'market-instance.lock', os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        if os.name == 'nt':
            import msvcrt
            os.write(fd, b'0'); os.lseek(fd, 0, 0); msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _FD = fd
        return True
    except OSError:
        os.close(fd)
        return False

def desktop_market_start(root, arguments, start):
    if arguments:
        if len(arguments) != 1 or not arguments[0].startswith('sjtu-assistant:'):
            return start()
        try: enqueue(root, arguments[0])
        except (MarketLinkError, ValueError): return 2
    if not _claim(root): return 0
    try:
        install_macos_handler(root)
        return start()
    finally:
        global _FD
        if _FD is not None: os.close(_FD); _FD = None

def install_macos_handler(root):
    import sys
    if sys.platform != 'darwin': return
    global _HANDLER
    import AppKit
    import objc
    class MarketURLHandler(AppKit.NSObject):
        @objc.signature(b'v@:@@')
        def handleURL_withReplyEvent_(self, event, reply):
            value = event.paramDescriptorForKeyword_(0x2D2D2D2D).stringValue()
            try: enqueue(root, str(value))
            except (MarketLinkError, ValueError, OSError): pass
    _HANDLER = MarketURLHandler.alloc().init()
    AppKit.NSAppleEventManager.sharedAppleEventManager().setEventHandler_andSelector_forEventClass_andEventID_(
        _HANDLER, 'handleURL:withReplyEvent:', 0x4755524C, 0x4755524C)

def _read_catalogue():
    try:
        request = urllib.request.Request(CATALOGUE_URL, headers={'User-Agent': 'SJTU-Market/1'})
        with urllib.request.urlopen(request, timeout=20) as response:
            if response.geturl() != CATALOGUE_URL: raise ValueError()
            data = response.read(8_000_001)
            if len(data) > 8_000_000: raise ValueError()
            rows = json.loads(data)
        if not isinstance(rows, list): raise ValueError()
        return rows
    except Exception:
        raise MarketLinkError('市场目录暂时无法读取，请检查网络后重试。') from None

def _substitute(value, fields):
    if isinstance(value, str):
        def replace(match):
            key = match.group(1)
            if key not in fields or not fields[key]: raise MarketLinkError('请填写配置项：' + key)
            return fields[key]
        return re.sub(r'\$\{([A-Za-z0-9_-]+)\}', replace, value)
    if isinstance(value, list): return [_substitute(v, fields) for v in value]
    if isinstance(value, dict): return {k: _substitute(v, fields) for k, v in value.items()}
    return value

class MarketSetup:
    def __init__(self, service, queue_root):
        self.service, self.queue_root = service, Path(queue_root)
        self.drafts = {}
        self.lock = threading.RLock()

    def pending(self):
        folder = self.queue_root / 'market-requests'
        if not folder.exists(): return {'request': None}
        for file in sorted(folder.glob('*.json')):
            if file.is_symlink(): continue
            try:
                if file.stat().st_size > 1000: raise ValueError()
                item = json.loads(file.read_text())
                if set(item) != {'kind', 'id'}: raise ValueError()
                request = parse_link('sjtu-assistant://market/install?kind=' + item['kind'] + '&id=' + item['id'])
                file.unlink()
                return {'request': request}
            except (OSError, ValueError, TypeError, KeyError, MarketLinkError): file.unlink(missing_ok=True)
        return {'request': None}

    def prepare(self, payload):
        if set(payload) != {'kind', 'id'}: raise MarketLinkError('准备配置只接收资源标识。')
        request = parse_link('sjtu-assistant://market/install?kind=' + payload['kind'] + '&id=' + payload['id'])
        item = next((row for row in _read_catalogue() if row.get('id') == request['id']), None)
        if not item or item.get('type') != ('MCP' if request['kind'] == 'mcp' else 'Skill'):
            raise MarketLinkError('当前市场未收录此资源。')
        token = uuid4().hex
        with self.lock:
            self.drafts = {k: v for k, v in self.drafts.items() if time.monotonic() - v['created'] < 600}
            if len(self.drafts) >= 8: raise MarketLinkError('请先完成或关闭已有配置。')
            self.drafts[token] = {'item': item, 'kind': request['kind'], 'created': time.monotonic()}
        return {'draftId': token, 'item': item, 'kind': request['kind']}

    def _draft(self, payload):
        with self.lock: draft = self.drafts.get(payload.get('draftId'))
        if not draft or time.monotonic() - draft['created'] >= 600: raise MarketLinkError('配置预览已过期，请重新打开市场资源。')
        return draft

    def _config(self, draft, fields):
        if type(fields) is not dict or len(fields) > 40 or any(type(k) is not str or type(v) is not str or len(v) > 4096 or '\0' in v for k, v in fields.items()):
            raise MarketLinkError('配置参数无效。')
        item = draft['item']
        for field in item.get('auth', {}).get('credentialFields', []):
            if field.get('required') and not fields.get(field['name']): raise MarketLinkError('请填写：' + field.get('label', field['name']))
        config = _substitute(item['connection'], fields)
        transport = config.pop('transport', config.get('type', 'streamable-http' if 'url' in config else 'stdio'))
        config['type'] = transport
        identity = 'market-' + item['id'].split('/')[-1]
        from .external_mcp import ExternalMCP
        config = ExternalMCP.normalize_config({'mcpServers': {identity: config}})[identity]
        return identity, config

    def confirm(self, payload):
        if set(payload) - {'draftId', 'fields', 'confirmed'} or payload.get('confirmed') is not True: raise MarketLinkError('请确认预览后继续配置。')
        draft = self._draft(payload)
        if draft['kind'] == 'skill':
            return self._install_skill(draft)
        identity, config = self._config(draft, payload.get('fields', {}))
        manager = self.service._external_mcp()
        if identity in manager.load(): raise MarketLinkError('此资源已配置，请在 MCP 页面修改，避免覆盖已有凭据。')
        manager.import_config({'mcpServers': {identity: config}})
        if draft['item'].get('auth', {}).get('method') == 'oauth':
            from .mcp_oauth import save_binding, save_client_registration
            save_binding(manager.path, identity, config['url'])
            fields = payload.get('fields', {})
            client_id = fields.get('CLIENT_ID') or fields.get('clientId')
            if client_id:
                save_client_registration(manager.path, config['url'], client_id, fields.get('CLIENT_SECRET') or fields.get('clientSecret'))
            return {'status': 'saved', 'serviceId': identity, 'oauth': True}
        return {'status': 'connected', 'serviceId': identity, 'services': manager.connect(identity)}

    def _install_skill(self, draft):
        item = draft['item']; url = item.get('download', ''); parsed = urlparse(url)
        if parsed.scheme != 'https' or parsed.hostname != 'github.com' or not parsed.path.startswith('/Augety-silence/sjtu-learning-assistant/releases/download/') or not parsed.path.endswith('.zip'):
            raise MarketLinkError('下载地址不在本项目资源仓库中。')
        expected = item.get('downloadInfo', {})
        if expected.get('bytes', 0) > 32 * 1024 * 1024: raise MarketLinkError('此技能超过应用导入限制，请使用其他兼容宿主。')
        try:
            with urllib.request.urlopen(url, timeout=30) as response: data = response.read(32 * 1024 * 1024 + 1)
        except Exception: raise MarketLinkError('技能包下载失败，请检查网络后重试。') from None
        if len(data) != expected.get('bytes') or hashlib.sha256(data).hexdigest() != expected.get('sha256'):
            raise MarketLinkError('技能包大小或校验值不一致，已停止导入。')
        with tempfile.TemporaryDirectory(prefix='sjtu-market-') as folder:
            file = Path(folder) / 'skill.zip'; file.write_bytes(data)
            return {'status': 'imported', 'result': self.service.ai_skill_import(str(file))}

    def oauth_start(self, payload):
        if set(payload) - {'serviceId', 'clientId', 'clientSecret'}: raise MarketLinkError('登录参数无效。')
        from .mcp_oauth import start_login
        return start_login(self.service._external_mcp(), payload['serviceId'], payload.get('clientId'), payload.get('clientSecret'))
