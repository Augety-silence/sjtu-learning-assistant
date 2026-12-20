"""为 Windows WebView2 选择真实可读写的用户数据目录。"""
from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from uuid import uuid4
from dataclasses import dataclass
from pathlib import Path


class BrowserStorageError(RuntimeError):
    def __init__(self):
        super().__init__('浏览器数据目录暂不可写。请关闭其他学习助手窗口，并检查当前用户的磁盘空间和文件夹权限后重试。学习资料和配置已保留。')


@dataclass(frozen=True)
class BrowserStorage:
    path: Path
    source: str
    recovered: bool


def _check_directory(path: Path):
    from .local_credential_store import validated_local_root
    # 与本机凭据目录使用相同的链接约束，不跟随用户替换的目录链接。
    validated_local_root(path, BrowserStorageError)
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise BrowserStorageError()
    validated_local_root(path, BrowserStorageError)


def _write_probe(directory: Path):
    # Windows 的 mkstemp 会在 ACL 拒写却被 os.access 判可写时反复重试。
    # 随机独占文件只对真实的名称碰撞重试，权限错误立即交给备用目录。
    for _attempt in range(3):
        name = directory / ('.sjtu-write-check-' + uuid4().hex)
        try:
            fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL
                         | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            break
        except FileExistsError:
            continue
    else:
        raise BrowserStorageError()
    try:
        with os.fdopen(fd, 'w+b') as stream:
            fd = None
            stream.write(b'SJTU WebView2 storage check')
            stream.flush()
            os.fsync(stream.fileno())
            stream.seek(0)
            if stream.read() != b'SJTU WebView2 storage check':
                raise BrowserStorageError()
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        Path(name).unlink(missing_ok=True)


def _probe_directory(path: Path):
    _check_directory(path)
    _write_probe(path)
    # WebView2 自己创建的是 EBWebView；只验证上层目录不足以发现旧子目录 ACL 问题。
    profile = path / 'EBWebView'
    _check_directory(profile)
    _write_probe(profile)
    default = profile / 'Default'
    try:
        default.lstat()
    except FileNotFoundError:
        return
    _check_directory(default)
    _write_probe(default)


def prepare_browser_storage(support_root: Path, *, purpose='desktop', profile='default', preferred=None, context=None):
    if purpose not in ('desktop', 'campus') or profile not in ('default', 'secondary'):
        raise BrowserStorageError()
    if context is not None:
        from .campus_web import SITES
        if purpose != 'campus' or type(context) is not str or context not in SITES:
            raise BrowserStorageError()
    root = Path(support_root).absolute()
    identity = hashlib.sha256(os.path.normcase(str(root.resolve())).encode('utf-8')).hexdigest()[:20]
    suffix = Path(profile) / context if context is not None else Path(profile)
    if preferred is None:
        preferred = root / ('webview' if purpose == 'desktop' else 'campus-webview2') / ('' if purpose == 'desktop' else suffix)
    candidates = [(Path(preferred), 'preferred')]
    local = os.environ.get('LOCALAPPDATA')
    if local and Path(local).is_absolute():
        candidates.append((Path(local) / 'SJTU-Learning-Assistant' / 'browser-data' / identity / purpose / suffix, 'local_app_data'))
    candidates.append((Path(tempfile.gettempdir()) / 'SJTU-Learning-Assistant' / 'browser-data' / identity / purpose / suffix, 'temporary'))
    seen = set()
    for candidate, source in candidates:
        key = os.path.normcase(str(candidate.absolute()))
        if key in seen:
            continue
        seen.add(key)
        try:
            _probe_directory(candidate)
            return BrowserStorage(candidate.resolve(), source, source != 'preferred')
        except (OSError, BrowserStorageError):
            continue
    raise BrowserStorageError()
