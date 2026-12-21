"""知识只读缓存：按文件身份失效，不缓存授权、目录或模型结论。"""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import hashlib
import os
from pathlib import Path
import stat
import sys
import threading
import time

_ACTIVE = ContextVar('knowledge_file_reads', default=None)
_CATALOGS = ContextVar('knowledge_call_catalogs', default=None)


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _path_identity(info):
    # Windows路径stat的ctime仍表示创建时间，fd fstat的ctime表示ChangeTime。
    # 打开路径时比较两者共有的创建时间；缓存身份仍保留fd的真正ChangeTime。
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_birthtime_ns)


def _open_readonly(path):
    return os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) |
                   getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))


class KnowledgeReadCache:
    def __init__(self, *, max_bytes=64 * 1024**2, max_entries=8192, stat_change_guard_ns=50_000_000):
        self.max_bytes, self.max_entries = max_bytes, max_entries
        self.stat_change_guard_ns = stat_change_guard_ns
        self._bytes, self._digests = OrderedDict(), OrderedDict()
        self._byte_paths, self._digest_paths = {}, {}
        self._size = 0
        self._lock = threading.RLock()
        self.disk_reads = self.cache_hits = self.disk_bytes = 0
        self.byte_evictions = self.digest_evictions = 0
        self._read_types = dict(markdown=0, index=0, original=0)

    def _record_read(self, path, size):
        self.disk_reads += 1
        self.disk_bytes += size
        suffix = Path(path).suffix.casefold()
        self._read_types['markdown' if suffix == '.md' else 'index' if suffix == '.json' else 'original'] += 1

    def _key(self, path, maximum):
        path = Path(path)
        info = path.stat(follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_size > maximum:
            raise ValueError('知识文件不是普通文件或超过读取上限。')
        if sys.platform == 'win32':
            descriptor = _open_readonly(path)
            try:
                opened = os.fstat(descriptor)
                after = path.stat(follow_symlinks=False)
                if (not stat.S_ISREG(opened.st_mode) or not stat.S_ISREG(after.st_mode)
                        or _path_identity(info) != _path_identity(opened)
                        or _path_identity(after) != _path_identity(opened)):
                    raise ValueError('知识文件读取前发生变化。')
                info = opened
            finally:
                os.close(descriptor)
        return (str(path.absolute()), _identity(info)), info

    def read(self, path, maximum):
        key, info = self._key(path, maximum)
        stable = time.time_ns() - max(info.st_mtime_ns, info.st_ctime_ns) >= self.stat_change_guard_ns
        with self._lock:
            if stable and key in self._bytes:
                self._bytes.move_to_end(key)
                self.cache_hits += 1
                return self._bytes[key]
        descriptor = _open_readonly(path)
        with os.fdopen(descriptor, 'rb') as stream:
            initial = os.fstat(stream.fileno())
            if not stat.S_ISREG(initial.st_mode) or _identity(initial) != _identity(info):
                raise ValueError('知识文件读取前发生变化。')
            value = stream.read(maximum + 1)
            if len(value) > maximum or _identity(os.fstat(stream.fileno())) != _identity(initial):
                raise ValueError('知识文件读取期间发生变化。')
        if self._key(path, maximum)[0] != key:
            raise ValueError('知识文件读取期间被替换。')
        with self._lock:
            self._record_read(path, len(value))
            # O(1)淘汰该路径旧版本；不对每一次冷读扫描整个LRU。
            old = self._byte_paths.pop(key[0], None)
            if old in self._bytes:
                self._size -= len(self._bytes.pop(old))
            # 某些磁盘的ctime只有毫秒精度；刚写入的文件先完整读取，
            # 避免同一时钟刻度内的等长编辑命中旧内容。
            if stable and len(value) <= self.max_bytes:
                self._bytes[key] = value
                self._byte_paths[key[0]] = key
                self._size += len(value)
                while self._size > self.max_bytes or len(self._bytes) > self.max_entries:
                    removed_key, removed = self._bytes.popitem(last=False)
                    self._byte_paths.pop(removed_key[0], None)
                    self.byte_evictions += 1
                    self._size -= len(removed)
        return value

    def fingerprint(self, path, maximum):
        key, info = self._key(path, maximum)
        stable = time.time_ns() - max(info.st_mtime_ns, info.st_ctime_ns) >= self.stat_change_guard_ns
        with self._lock:
            if stable and key in self._digests:
                self._digests.move_to_end(key)
                self.cache_hits += 1
                return dict(self._digests[key])
            payload = self._bytes.get(key) if stable else None
        if payload is not None:
            digest = hashlib.sha256(payload).hexdigest()
        else:
            descriptor = _open_readonly(path)
            with os.fdopen(descriptor, 'rb') as stream:
                initial = os.fstat(stream.fileno())
                if not stat.S_ISREG(initial.st_mode) or _identity(initial) != _identity(info):
                    raise ValueError('知识文件校验前发生变化。')
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
                if _identity(os.fstat(stream.fileno())) != _identity(initial):
                    raise ValueError('知识文件校验期间发生变化。')
                digest = digest.hexdigest()
            if self._key(path, maximum)[0] != key:
                raise ValueError('知识文件校验期间被替换。')
            with self._lock:
                self._record_read(path, info.st_size)
        value = dict(size=info.st_size, sha256=digest,
                     identity=[info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns])
        with self._lock:
            old = self._digest_paths.pop(key[0], None)
            if old in self._digests:
                self._digests.pop(old)
            if stable:
                self._digests[key] = value
                self._digest_paths[key[0]] = key
            while len(self._digests) > self.max_entries:
                removed_key, _ = self._digests.popitem(last=False)
                self._digest_paths.pop(removed_key[0], None)
                self.digest_evictions += 1
        return dict(value)

    def metrics(self):
        with self._lock:
            return dict(disk_reads=self.disk_reads, disk_bytes=self.disk_bytes,
                        cache_hits=self.cache_hits, cached_bytes=self._size,
                        cached_files=len(self._bytes), cached_digests=len(self._digests),
                        byte_evictions=self.byte_evictions, digest_evictions=self.digest_evictions,
                        disk_reads_by_type=dict(self._read_types))


def current_read_cache():
    return _ACTIVE.get()


def call_catalogs():
    return _CATALOGS.get()


@contextmanager
def read_scope(cache):
    if _ACTIVE.get() is cache:
        yield
        return
    token = _ACTIVE.set(cache)
    catalog_token = _CATALOGS.set({})
    try:
        yield
    finally:
        _CATALOGS.reset(catalog_token)
        _ACTIVE.reset(token)


def scoped_reads(function):
    @wraps(function)
    def wrapped(self, *args, **kwargs):
        owner = getattr(self, 'knowledge', self)
        cache = getattr(owner, '_read_cache', None)
        if cache is None:
            return function(self, *args, **kwargs)
        with read_scope(cache):
            return function(self, *args, **kwargs)
    return wrapped
