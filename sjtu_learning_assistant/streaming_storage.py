"""Shared admission control and verified placement for Canvas and recording originals."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading

from .local_file_lock import exclusive_file_lock
from .storage_management import digest, disk_usage, safe

LIMIT = 1024 ** 3
_gate = threading.Lock()
_budget = ContextVar("streaming_budget", default=None)


class StoragePaused(InterruptedError):
    pass


def low_power() -> bool:
    try:
        if sys.platform == "darwin":
            from Foundation import NSProcessInfo
            return bool(NSProcessInfo.processInfo().isLowPowerModeEnabled())
        if sys.platform == "win32":
            import ctypes
            status = (ctypes.c_ubyte * 12)()
            return bool(ctypes.windll.kernel32.GetSystemPowerStatus(status) and status[3] == 1)
    except (ImportError, AttributeError, OSError):
        pass
    return False


def remaining(default):
    budget = _budget.get()
    if budget is None:
        return default
    available = budget()
    if available <= 0:
        raise StoragePaused("临时空间达到上限，等待释放。")
    return min(default, available)


@contextmanager
def download_window(archive, recording=None):
    cache = Path(archive)/'Knowledge Markdown'/'Current Term'/'.cache'
    if not safe(cache) or recording and not safe(recording):
        raise ValueError("临时目录不安全。")
    if low_power():
        raise StoragePaused("低电量模式下暂停新下载。")

    def available():
        used = disk_usage(cache)
        if recording:
            used += disk_usage(recording/'jobs', media_only=True)
        return LIMIT - used

    with _gate:
        # Both workers use the same profile lock, including across processes.
        guard = (recording.parent if recording else Path(archive)) / '.stream.lock'
        guard.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not safe(guard):
            raise ValueError("临时目录不安全。")
        with guard.open('a+b') as stream, exclusive_file_lock(stream.fileno()):
            token = _budget.set(available)
            try:
                remaining(LIMIT)
                yield
            finally:
                _budget.reset(token)


def place_original(path, root, name, expected, policy, cloud):
    from .cloud_archive_service import safe_filename
    if not re.fullmatch("[a-f0-9]{64}", expected) or digest(path) != expected:
        raise ValueError("原件已变化，保留缓存。")
    name = re.sub(r'[<>:"|?*]', '_', safe_filename(name))
    if policy == 'cloud':
        if cloud is None:
            raise ValueError("交大云盘未连接。")
        remote = cloud.upload_verified_original(path, name, expected)
        return dict(file=path.name, sha256=expected, cloud_path=remote, readback_verified=True)
    if policy != 'local':
        raise ValueError("原件保存方式无效。")
    directory = Path(root)/'学习助手原件'/expected[:16]
    destination = directory/name
    if not safe(destination):
        raise ValueError("原件目录不安全。")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not destination.exists():
        # A separate inode protects edits to the retained copy even across volumes.
        fd, temp_name = tempfile.mkstemp(dir=directory)
        temp = Path(temp_name)
        try:
            with os.fdopen(fd, 'wb') as output, path.open('rb') as source:
                shutil.copyfileobj(source, output, 1024*1024)
                output.flush()
                os.fsync(output.fileno())
            if digest(temp) != expected:
                raise ValueError("本地原件校验失败。")
            os.link(temp, destination)
        finally:
            temp.unlink(missing_ok=True)
    if digest(destination) != expected:
        raise ValueError("已有原件已编辑，保留两份文件。")
    return dict(file=path.name, sha256=expected, local_path=str(destination))
