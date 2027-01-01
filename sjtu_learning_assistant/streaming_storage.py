"""Shared admission control and verified placement for Canvas and recording originals."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import threading

from .local_file_lock import exclusive_file_lock
from .storage_management import digest, safe

LIMIT = 1024 ** 3
MIN_FREE_BYTES = 1024 ** 3
_gate = threading.Lock()
_budget = ContextVar("streaming_budget", default=None)


def free_after_reserve(path):
    path = Path(path)
    while not path.exists() and path != path.parent:
        path = path.parent
    return max(0, shutil.disk_usage(path).free - MIN_FREE_BYTES)


class StoragePaused(InterruptedError):
    def __init__(self, message, *, file_specific=False):
        super().__init__(message)
        self.file_specific = file_specific


def is_disk_pressure(exc):
    # SQLAlchemy wraps sqlite3 errors; sqlite3 reports SQLITE_FULL, not ENOSPC.
    cause = getattr(exc, 'orig', exc)
    if isinstance(cause, OSError):
        return cause.errno in {errno.ENOSPC, getattr(errno, 'EDQUOT', errno.ENOSPC)}
    return isinstance(cause, sqlite3.Error) and getattr(cause, 'sqlite_errorcode', None) == sqlite3.SQLITE_FULL


@contextmanager
def pause_on_disk_pressure():
    """The disk can fill after admission (including during fsync or a DB commit)."""
    try:
        yield
    except Exception as exc:
        if is_disk_pressure(exc):
            raise StoragePaused('磁盘可用空间不足，已保留原件和现有记录，等待释放。', file_specific=True) from exc
        raise


def sync_directory_chain(directory: Path, root: Path):
    """On POSIX make newly linked names and any new ancestors durable up to root."""
    if os.name == 'nt':
        return
    directory, root = Path(directory), Path(root)
    if not directory.is_relative_to(root) or '..' in directory.parts:
        raise ValueError('待同步的目录不在归档根目录内。')
    while True:
        fd = os.open(directory, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        if directory == root:
            break
        directory = directory.parent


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
    available = budget.available(default) if isinstance(budget, _WindowBudget) else budget()
    if available <= 0:
        raise StoragePaused("临时空间达到上限，等待释放。")
    return min(default, available)


def _count_tree(root, *, omit=(), media_only=False, cap=None):
    """One traversal: prune retained subtrees, never follow directory links.

    No TTL/cross-window cache: in-place growth in any active nested file is
    visible at the next admission/remaining() call, not just on parent mtime.
    """
    if not safe(root):
        raise ValueError('临时目录不安全。')
    pending, total = [os.fspath(root)], 0
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.path not in omit and not getattr(entry, 'is_junction', lambda: False)():
                                pending.append(entry.path)
                        elif ((not media_only or entry.name.endswith(('.mp4', '.download', '.m4a')))
                              and entry.is_file(follow_symlinks=False)):
                            info = entry.stat(follow_symlinks=False)
                            if stat.S_ISREG(info.st_mode):
                                total += info.st_size
                                if cap is not None and total >= cap:
                                    return cap
                    except FileNotFoundError:
                        continue  # entry was removed between readdir and stat
        except FileNotFoundError:
            continue
    return total


class _WindowBudget:
    def __init__(self, cache, recording, omitted):
        self.cache = cache
        self.recording = recording
        self.omitted = omitted

    def available(self, requested):
        used = _count_tree(self.cache, omit=self.omitted, cap=LIMIT)
        # When the worst possible recording charge still admits this exact
        # request, counting recordings cannot change the returned allowance.
        if self.recording and used < LIMIT:
            charge = LIMIT // 4
            if LIMIT - used - charge < requested:
                charge = _count_tree(self.recording/'jobs', media_only=True, cap=charge)
            used += charge
        physical = free_after_reserve(self.cache)
        if self.recording:
            physical = min(physical, free_after_reserve(self.recording))
        return min(LIMIT - used, physical)


class _StreamMeter:
    """The previous remaining() admitted this stream. Recheck physical headroom
    before each write; periodically reconcile the logical cap for external writes.
    Unflushed bytes are never assumed to be available again.
    """
    RECHECK_BYTES = 4 * 1024**2

    def __init__(self, directory, *, receipt_bytes=0):
        self.directory = directory
        self.receipt_bytes = receipt_bytes
        self.budget = _budget.get()
        self.written = 0
        self.next_check = self.RECHECK_BYTES
        self.allowance = None

    def before(self, out, size):
        if not isinstance(self.budget, _WindowBudget):
            return  # manual archive without a shared streaming window: unchanged
        if self.written + size >= self.next_check:
            out.flush()
            self.allowance = self.written + self.budget.available(self.RECHECK_BYTES + size + self.receipt_bytes) - self.receipt_bytes
            self.next_check = self.written + size + self.RECHECK_BYTES
        # Buffered IO can hide bytes from statvfs; account for all such bytes.
        buffered = max(0, self.written - os.fstat(out.fileno()).st_size)
        if ((self.allowance is not None and self.written + size > self.allowance)
                or size + buffered + self.receipt_bytes > free_after_reserve(self.directory)):
            raise StoragePaused('临时空间不足，等待释放。', file_specific=True)

    def write(self, out, data):
        self.before(out, len(data))
        amount = out.write(data)
        if amount != len(data):
            raise OSError('本地写入不完整，原件未提交。')
        self.written += amount

    def finish(self, out):
        if isinstance(self.budget, _WindowBudget):
            out.flush()
            # At exactly zero the capped physical reading cannot distinguish an
            # exact fit from breached reserve; fail closed even for a zero receipt.
            required = max(1, self.receipt_bytes)
            if self.budget.available(required) < required:
                raise StoragePaused('临时空间不足，等待释放。', file_specific=True)


@contextmanager
def download_window(archive, recording=None, *, retained=()):
    cache = Path(archive)/'Knowledge Markdown'/'Current Term'/'.cache'
    if not safe(cache) or recording and not safe(recording):
        raise ValueError("临时目录不安全。")
    if low_power():
        raise StoragePaused("低电量模式下暂停新下载。")
    # Failed conversions deliberately keep their temporary original for a later
    # retry. Those retained directories must not starve the active queue.
    omitted = set()
    for item in retained or ():
        path = Path(item)
        if path != cache and path.is_relative_to(cache) and '..' not in path.parts:
            omitted.add(os.fspath(path))  # honored only for encountered real directories

    available = _WindowBudget(cache, recording, omitted)

    with _gate:
        # Both workers use the same profile lock, including across processes.
        guard = (recording.parent if recording else Path(archive)) / '.stream.lock'
        guard.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not safe(guard):
            raise ValueError("临时目录不安全。")
        with guard.open('a+b') as stream, exclusive_file_lock(stream.fileno()):
            token = _budget.set(available)
            try:
                remaining(1)  # Admission only tests non-zero headroom, not its exact size.
                yield
            finally:
                _budget.reset(token)


def receive_cloud_original(provider, remote_path, directory, *, source_id, expected_size,
                           expected_sha256, max_bytes, cancelled):
    """只读取已登记的云盘对象，用与 Canvas 一致的本地收据交接原件。"""
    from .cloud_storage import CloudIntegrityError
    if cancelled():
        raise InterruptedError()
    if not safe(directory) or not directory.is_dir():
        raise ValueError('临时下载目录不安全。')
    if type(expected_size) is not int or not 0 <= expected_size <= max_bytes:
        raise ValueError('云盘登记大小无效或超过安全上限。')
    if expected_sha256 is not None and not re.fullmatch(r'[a-fA-F0-9]{64}', expected_sha256):
        raise CloudIntegrityError('云盘原件登记哈希无效。')
    if expected_size + 4096 > remaining(max_bytes + 4096):
        raise StoragePaused('临时空间不足，等待释放。', file_specific=True)

    def identity(info):
        return info.size, info.etag, info.modified_at

    before = provider.get_info(remote_path)
    if before.is_directory or before.size != expected_size:
        raise CloudIntegrityError('云盘原件大小或类型与登记不一致。')
    if cancelled():
        raise InterruptedError()
    checksum = hashlib.sha256()
    meter = _StreamMeter(directory, receipt_bytes=4096)
    size = 0
    target = directory / 'source.bin'
    with tempfile.NamedTemporaryFile(mode='wb', prefix='.cloud-download-', dir=directory, delete=False) as output:
        temporary = Path(output.name)
        try:
            stream = provider.download_stream(remote_path)
            try:
                for chunk in stream:
                    if cancelled():
                        raise InterruptedError()
                    if not isinstance(chunk, bytes) or size + len(chunk) > expected_size:
                        raise CloudIntegrityError('云盘原件数据超出登记大小或格式无效。')
                    meter.write(output, chunk)
                    size = meter.written
                    checksum.update(chunk)
            finally:
                close = getattr(stream, 'close', None)
                if close is not None:
                    close()
            observed = checksum.hexdigest()
            if size != expected_size or (expected_sha256 is not None and observed != expected_sha256.lower()):
                raise CloudIntegrityError('云盘原件内容与登记不一致。')
            if cancelled():
                raise InterruptedError()
            after = provider.get_info(remote_path)
            if after.is_directory or identity(before) != identity(after):
                raise CloudIntegrityError('云盘原件在下载期间变化。')
            if cancelled():
                raise InterruptedError()
            meter.finish(output)
            output.flush()
            os.fsync(output.fileno())
            output.close()
            with (directory / 'download.json').open('x', encoding='utf-8') as receipt:
                json.dump(dict(source_id=source_id, size=size, sha256=observed), receipt)
                receipt.flush()
                os.fsync(receipt.fileno())
            os.link(temporary, target)
        finally:
            output.close()
            temporary.unlink(missing_ok=True)
    sync_directory_chain(directory, directory)
    return target, size, observed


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
        if path.stat().st_size > free_after_reserve(directory):
            raise StoragePaused('本地归档磁盘空间不足，原件缓存已保留。', file_specific=True)
        # A separate inode protects edits to the retained copy even across volumes.
        fd, temp_name = tempfile.mkstemp(prefix='.sjtu-original-', dir=directory)
        temp = Path(temp_name)
        try:
            with os.fdopen(fd, 'wb') as output, path.open('rb') as source:
                shutil.copyfileobj(source, output, 1024*1024)
                output.flush()
                os.fsync(output.fileno())
            if digest(temp) != expected:
                raise ValueError("本地原件校验失败。")
            try:
                os.link(temp, destination)
            except FileExistsError:
                pass  # Another publisher won; verify the existing bytes below.
        finally:
            temp.unlink(missing_ok=True)
    # A crash strictly between link and removal of its staging name can leave
    # two names for the target inode. Keep unknown links; never remove them here.
    fd = os.open(destination, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
    with os.fdopen(fd, 'rb') as archived:
        if not stat.S_ISREG(os.fstat(archived.fileno()).st_mode) or hashlib.file_digest(archived, 'sha256').hexdigest() != expected:
            raise ValueError("已有原件已编辑，保留两份文件。")
        if os.name != 'nt':
            os.fsync(archived.fileno())
    sync_directory_chain(directory, Path(root))
    return dict(
        file=path.name,
        sha256=expected,
        local_path=str(destination),
        local_relative=destination.relative_to(Path(root)).as_posix(),
    )
