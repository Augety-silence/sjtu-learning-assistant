"""One-click SJTU Cloud Drive backup and cross-device restore for Knowledge Markdown."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Callable, ContextManager

from sjtu_learning_assistant import __version__
from sjtu_learning_assistant.cloud_archive_service import redact_public_text
from sjtu_learning_assistant.cloud_storage import (
    CloudAuthError,
    CloudConflictError,
    CloudItem,
    CloudNotFoundError,
    CloudStorageError,
    CloudStorageProvider,
    CloudTimeoutError,
)
from sjtu_learning_assistant.knowledge_documents import KnowledgeTargetBusy, target_lock
from sjtu_learning_assistant.path_safety import is_macos_system_alias

REMOTE_KB_FOLDER: tuple[str, ...] = ("交大学习助手",)
BACKUP_NAME_RE = re.compile(r"^sjtu-knowledge-backup-(\d{8}T\d{6}Z)-[0-9a-f]{8}\.zip$")
BACKUP_MANIFEST_NAME = "BACKUP_MANIFEST.json"

SIMPLE_UPLOAD_LIMIT = 8 * 1024 * 1024
MULTIPART_CHUNK_SIZE = 4 * 1024 * 1024
DOWNLOAD_CHUNK_SIZE = 256 * 1024

MAX_BACKUP_FILES = 100_000
MAX_SINGLE_FILE_BYTES = 64 * 1024 * 1024
MAX_BACKUP_RAW_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024 * 1024

LOCAL_SUMMARY_CACHE_TTL_SECONDS = 20.0
REMOTE_LIST_CACHE_TTL_SECONDS = 20.0

ALWAYS_INCLUDE_ROOTS = frozenset({"Courses", "Wiki", "Recordings ASR", "99_System"})
TEXT_ONLY_ROOTS = frozenset({"90_Inbox", "Current Term"})
ALLOWED_RESTORE_ROOTS = ALWAYS_INCLUDE_ROOTS | TEXT_ONLY_ROOTS
TEXT_ONLY_EXTENSIONS = frozenset({".md", ".json", ".txt"})
TOP_LEVEL_MANIFESTS = (
    "99_System/Course-Sync.json",
    "99_System/Course-Wiki.json",
    "99_System/Course-Profiles.json",
    "99_System/Course-Path-Moves.json",
)
TRANSIENT_SUFFIXES = (".lock", ".tmp", ".part")
_ALLOWED_COURSE_META_KEYS = (
    "course_id",
    "course_name",
    "term_id",
    "term_name",
    "course_file_source_id",
)
_FOREIGN_POSIX_HOME_RE = re.compile(r"/Users/[^\s'\"<>]+")
_FOREIGN_WIN_HOME_RE = re.compile(r"(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\s'\"<>]+")


def sanitize_public_text(value: object) -> str:
    text = redact_public_text(str(value or ""))
    text = _FOREIGN_POSIX_HOME_RE.sub("~", text)
    text = _FOREIGN_WIN_HOME_RE.sub("~", text)
    return text


class KnowledgeCloudBackupError(CloudStorageError):
    """User-safe error for Knowledge Markdown cloud backup and restore."""

    def __str__(self) -> str:
        return sanitize_public_text(super().__str__())


def _is_excluded_name(name: str) -> bool:
    if not name or name.startswith("."):
        return True
    lowered = name.casefold()
    if lowered == "thumbs.db":
        return True
    return lowered.endswith(TRANSIENT_SUFFIXES)


def _is_included_relpath(rel_parts: tuple[str, ...]) -> bool:
    if len(rel_parts) < 2:
        return False
    if any(_is_excluded_name(part) for part in rel_parts):
        return False
    top = rel_parts[0]
    if top in ALWAYS_INCLUDE_ROOTS:
        return True
    if top in TEXT_ONLY_ROOTS:
        return Path(rel_parts[-1]).suffix.casefold() in TEXT_ONLY_EXTENSIONS
    return False


def _validate_archive_entry_path(raw_name: str) -> tuple[str, ...]:
    if (
        type(raw_name) is not str
        or not raw_name
        or len(raw_name) > 1024
        or "\\" in raw_name
        or "\x00" in raw_name
        or raw_name.startswith("/")
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_name)
    ):
        raise KnowledgeCloudBackupError("备份压缩包包含非法路径，已拒绝恢复。")
    posix = PurePosixPath(raw_name)
    if posix.is_absolute():
        raise KnowledgeCloudBackupError("备份压缩包包含绝对路径，已拒绝恢复。")
    parts = posix.parts
    if not parts or any(part in {".", "..", ""} for part in parts) or ":" in parts[0]:
        raise KnowledgeCloudBackupError("备份压缩包包含越界路径，已拒绝恢复。")
    if len(parts) < 2 or parts[0] not in ALLOWED_RESTORE_ROOTS:
        raise KnowledgeCloudBackupError("备份压缩包包含未授权目录，已拒绝恢复。")
    if any(_is_excluded_name(part) for part in parts):
        raise KnowledgeCloudBackupError("备份压缩包包含禁止恢复的临时文件或隐藏文件。")
    return parts


def _assert_safe_ancestor_chain(path: Path) -> None:
    if not path.is_absolute():
        raise KnowledgeCloudBackupError("本地知识库路径必须是绝对路径。")
    for ancestor in (path, *path.parents):
        if ancestor.is_symlink() and not is_macos_system_alias(ancestor):
            raise KnowledgeCloudBackupError("本地知识库路径包含符号链接，已拒绝操作。")


def _ensure_safe_dir(directory: Path) -> None:
    _assert_safe_ancestor_chain(directory)
    if directory.exists():
        if directory.is_symlink() and not is_macos_system_alias(directory):
            raise KnowledgeCloudBackupError("本地知识库目录不能是符号链接。")
        if not directory.is_dir():
            raise KnowledgeCloudBackupError("本地知识库目标路径不是目录。")
        return
    # Walk from nearest existing ancestor downward so no intermediate symlink can be followed.
    missing: list[Path] = []
    cur = directory
    while not cur.exists():
        missing.append(cur)
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    _assert_safe_ancestor_chain(cur)
    for part in reversed(missing):
        part.mkdir(exist_ok=True)
        if part.is_symlink():
            raise KnowledgeCloudBackupError("创建目录时检测到符号链接，已中止。")


def _safe_km_path(km_root: Path, rel: str) -> Path:
    parts = _validate_archive_entry_path(rel)
    _assert_safe_ancestor_chain(km_root)
    current = km_root
    for part in parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise KnowledgeCloudBackupError("本地知识库子目录包含符号链接，已拒绝操作。")
    target = current / parts[-1]
    if target.is_symlink():
        raise KnowledgeCloudBackupError("本地知识库目标文件是符号链接，已拒绝覆盖。")
    if not target.is_relative_to(km_root):
        raise KnowledgeCloudBackupError("本地知识库目标路径越界。")
    if os.name == "nt" and target.exists() and not target.resolve().is_relative_to(km_root.resolve()):
        raise KnowledgeCloudBackupError("本地知识库目标路径越界。")
    return target


def _open_regular_readonly(path: Path) -> int:
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise KnowledgeCloudBackupError("目标不是普通文件，已跳过或拒绝。")
    except BaseException:
        os.close(fd)
        raise
    return fd


def _read_regular_bytes(path: Path, maximum: int) -> bytes:
    fd = _open_regular_readonly(path)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if info.st_size > maximum:
            raise KnowledgeCloudBackupError("文件超过大小上限。")
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise KnowledgeCloudBackupError("文件超过大小上限。")
    return data


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    _ensure_safe_dir(target.parent)
    if target.is_symlink():
        raise KnowledgeCloudBackupError("拒绝写入符号链接目标。")
    if target.exists() and target.is_dir():
        raise KnowledgeCloudBackupError("目标位置是目录，无法写入文件。")
    fd, temp_name = tempfile.mkstemp(
        prefix=".sjtu-kb-", suffix=".tmp", dir=str(target.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if target.is_symlink():
            raise KnowledgeCloudBackupError("目标在写入期间变为符号链接。")
        os.replace(temp_path, target)
    except BaseException:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _parse_backup_created_at(name: str, fallback: str | None) -> str | None:
    match = BACKUP_NAME_RE.fullmatch(name)
    if match:
        stamp = match.group(1)
        try:
            dt = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            return dt.isoformat().replace("+00:00", "Z")
        except ValueError:
            pass
    return fallback


def _timestamp_sort_key(value: str | None) -> float:
    if not value:
        return 0.0
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return 0.0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _sanitize_course_metadata(raw: Any) -> dict[str, dict[str, str]]:
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, dict[str, str]] = {}
    for rel, meta in raw.items():
        if type(rel) is not str or not rel or "\\" in rel or "\x00" in rel:
            continue
        posix = PurePosixPath(rel)
        if posix.is_absolute() or any(part in {".", "..", ""} for part in posix.parts):
            continue
        if not isinstance(meta, dict):
            continue
        item: dict[str, str] = {}
        for key in _ALLOWED_COURSE_META_KEYS:
            val = meta.get(key)
            if type(val) is str and val.strip():
                item[key] = sanitize_public_text(val.strip())[:512]
        if item:
            cleaned[rel] = item
    return cleaned


class _ProgressReader:
    """Wrap a binary stream to report upload byte progress and honour cancellation."""

    def __init__(
        self,
        stream: BinaryIO,
        total: int,
        on_progress: Callable[[int], None],
        cancel_event: threading.Event,
    ) -> None:
        self._stream = stream
        self._total = max(0, total)
        self._on_progress = on_progress
        self._cancel = cancel_event

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise KnowledgeCloudBackupError("知识库备份已取消。")

    def read(self, size: int = -1) -> bytes:
        self._check_cancel()
        chunk = self._stream.read(size)
        if isinstance(chunk, bytes):
            pos = min(self._total, self._stream.tell())
            self._on_progress(pos)
        return chunk

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        self._check_cancel()
        pos = self._stream.seek(offset, whence)
        self._on_progress(min(self._total, max(0, pos)))
        return pos

    def tell(self) -> int:
        return self._stream.tell()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


def _empty_job_state() -> dict[str, Any]:
    return {
        "status": "idle",
        "phase": "idle",
        "message": None,
        "done": 0,
        "total": 0,
        "current_file": None,
        "started_at": None,
        "finished_at": None,
        "result": None,
        "error": None,
    }


def _empty_local_summary() -> dict[str, int]:
    return {
        "total_files": 0,
        "markdown_files": 0,
        "wiki_files": 0,
        "system_files": 0,
        "estimated_bytes": 0,
    }


class KnowledgeCloudBackupService:
    """Thread-safe one-click SJTU Cloud Drive backup & restore for Knowledge Markdown."""

    def __init__(
        self,
        settings_getter: Callable[[], Any],
        provider_factory: Callable[[], CloudStorageProvider],
        *,
        auth_checker: Callable[[], bool] | None = None,
        metadata_getter: Callable[[], dict[str, dict[str, Any]]] | None = None,
        pause_sync_context: Callable[[], ContextManager[Any]] | None = None,
        on_restored: Callable[[], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        now_provider: Callable[[], datetime] | None = None,
        simple_upload_limit: int = SIMPLE_UPLOAD_LIMIT,
        max_archive_bytes: int = MAX_ARCHIVE_BYTES,
    ) -> None:
        self._settings_getter = settings_getter
        self._provider_factory = provider_factory
        self._auth_checker = auth_checker or (lambda: True)
        self._metadata_getter = metadata_getter or (lambda: {})
        self._pause_sync_context = pause_sync_context or nullcontext
        self._on_restored = on_restored or (lambda: None)
        self._clock = clock
        self._now_provider = now_provider or (lambda: datetime.now(timezone.utc))
        self._simple_upload_limit = max(1, int(simple_upload_limit))
        self._max_archive_bytes = max(1, int(max_archive_bytes))

        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._closed = False

        self._backup_job: dict[str, Any] = _empty_job_state()
        self._restore_job: dict[str, Any] = _empty_job_state()
        self._worker_thread: threading.Thread | None = None
        self._active_temp_files: set[Path] = set()

        self._local_cache: tuple[bool, dict[str, int]] | None = None
        self._local_cache_at: float = float("-inf")
        self._remote_cache: list[dict[str, Any]] | None = None
        self._remote_cache_at: float = float("-inf")

    def _now_utc(self) -> datetime:
        dt = self._now_provider()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    def _now_iso(self) -> str:
        return self._now_utc().isoformat()

    def _km_root(self) -> tuple[Path, Path]:
        settings = self._settings_getter()
        archive_root = Path(os.path.abspath(str(Path(settings.archive_root).expanduser())))
        return archive_root, archive_root / "Knowledge Markdown"

    def _track_temp(self, path: Path) -> None:
        with self._lock:
            self._active_temp_files.add(path)

    def _cleanup_temp(self, path: Path) -> None:
        with self._lock:
            self._active_temp_files.discard(path)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    @staticmethod
    def _close_provider(provider: Any) -> None:
        close = getattr(provider, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    def _scan_local_summary(self, km_root: Path) -> tuple[bool, dict[str, int]]:
        if not km_root.exists():
            return False, _empty_local_summary()
        if km_root.is_symlink() or not km_root.is_dir():
            return False, _empty_local_summary()
        summary = _empty_local_summary()
        for top_name in sorted(ALLOWED_RESTORE_ROOTS):
            sub = km_root / top_name
            if not sub.exists() or sub.is_symlink() or not sub.is_dir():
                continue
            for folder, directories, files in os.walk(sub, followlinks=False):
                directories[:] = sorted(
                    d
                    for d in directories
                    if not _is_excluded_name(d) and not (Path(folder) / d).is_symlink()
                )
                folder_path = Path(folder)
                for name in sorted(files):
                    if _is_excluded_name(name):
                        continue
                    file_path = folder_path / name
                    if file_path.is_symlink():
                        continue
                    rel_parts = file_path.relative_to(km_root).parts
                    if not _is_included_relpath(rel_parts):
                        continue
                    try:
                        st = file_path.lstat()
                    except OSError:
                        continue
                    if not stat.S_ISREG(st.st_mode):
                        continue
                    summary["total_files"] += 1
                    summary["estimated_bytes"] += st.st_size
                    if name.casefold().endswith(".md"):
                        summary["markdown_files"] += 1
                    if top_name == "Wiki":
                        summary["wiki_files"] += 1
                    elif top_name == "99_System":
                        summary["system_files"] += 1
                    if summary["total_files"] >= MAX_BACKUP_FILES:
                        return True, summary
        return True, summary

    def _list_remote_backups(self, provider: CloudStorageProvider) -> list[dict[str, Any]]:
        try:
            items = list(provider.iter_directory(REMOTE_KB_FOLDER, page_size=500))
        except CloudNotFoundError:
            return []
        entries: list[tuple[tuple[float, float, str], dict[str, Any]]] = []
        for item in items:
            if item.is_directory or not BACKUP_NAME_RE.fullmatch(item.name):
                continue
            created_at = _parse_backup_created_at(item.name, item.created_at)
            sort_key = (
                _timestamp_sort_key(created_at),
                _timestamp_sort_key(item.modified_at),
                item.name,
            )
            entries.append(
                (
                    sort_key,
                    {
                        "name": item.name,
                        "path": list(REMOTE_KB_FOLDER + (item.name,)),
                        "size": item.size,
                        "created_at": created_at,
                        "modified_at": item.modified_at,
                    },
                )
            )
        entries.sort(key=lambda pair: pair[0], reverse=True)
        return [entry for _, entry in entries]

    def status(self, *, refresh: bool = False) -> dict[str, Any]:
        _, km_root = self._km_root()
        now = self._clock()
        with self._lock:
            job_running = (
                self._backup_job["status"] == "running"
                or self._restore_job["status"] == "running"
            )
            local_cached = self._local_cache
            local_fresh = (
                local_cached is not None
                and (now - self._local_cache_at) < LOCAL_SUMMARY_CACHE_TTL_SECONDS
            )
            remote_cached = self._remote_cache
            remote_fresh = (
                remote_cached is not None
                and (now - self._remote_cache_at) < REMOTE_LIST_CACHE_TTL_SECONDS
            )

        if refresh or (not local_fresh and not job_running):
            local_exists, local_summary = self._scan_local_summary(km_root)
            with self._lock:
                self._local_cache = (local_exists, local_summary)
                self._local_cache_at = self._clock()
        elif local_cached is not None:
            local_exists, local_summary = local_cached
        else:
            local_exists = km_root.is_dir() and not km_root.is_symlink()
            local_summary = _empty_local_summary()

        available = bool(self._auth_checker())
        availability_message: str | None = None
        if not available:
            availability_message = (
                "尚未连接交大云盘；请先登录校园账号或在“系统设置 → 交大云盘”配置 UserToken。"
            )
            remote_backups: list[dict[str, Any]] = []
        else:
            if refresh or (not remote_fresh and not job_running):
                provider = self._provider_factory()
                try:
                    remote_backups = self._list_remote_backups(provider)
                finally:
                    self._close_provider(provider)
                with self._lock:
                    self._remote_cache = remote_backups
                    self._remote_cache_at = self._clock()
            else:
                remote_backups = list(remote_cached or [])

        with self._lock:
            backup_job = copy.deepcopy(self._backup_job)
            restore_job = copy.deepcopy(self._restore_job)

        return {
            "available": available,
            "availability_message": availability_message,
            "remote_folder": REMOTE_KB_FOLDER[0],
            "local_root_name": "Knowledge Markdown",
            "local_exists": local_exists,
            "local_summary": dict(local_summary),
            "remote_backups": [dict(item) for item in remote_backups],
            "backup_job": backup_job,
            "restore_job": restore_job,
        }

    def _invalidate_caches(self) -> None:
        with self._lock:
            self._local_cache = None
            self._local_cache_at = float("-inf")
            self._remote_cache = None
            self._remote_cache_at = float("-inf")

    def _update_job(self, kind: str, **fields: Any) -> None:
        with self._lock:
            target = self._backup_job if kind == "backup" else self._restore_job
            target.update(fields)

    def start_backup(self) -> dict[str, str]:
        if not self._auth_checker():
            raise CloudAuthError(
                "尚未连接交大云盘；请先登录校园账号或在“系统设置 → 交大云盘”配置 UserToken。"
            )
        with self._lock:
            if self._closed:
                raise KnowledgeCloudBackupError("应用正在关闭，无法启动知识库备份。")
            if self._backup_job["status"] == "running":
                return {"status": "already_running"}
            if self._restore_job["status"] == "running":
                raise KnowledgeCloudBackupError("正在执行知识库恢复，请等待完成后再备份。")
            self._cancel.clear()
            self._backup_job = {
                "status": "running",
                "phase": "scanning",
                "message": "正在扫描本地知识库文件…",
                "done": 0,
                "total": 0,
                "current_file": None,
                "started_at": self._now_iso(),
                "finished_at": None,
                "result": None,
                "error": None,
            }
            thread = threading.Thread(
                target=self._run_backup_worker,
                name="sjtu-kb-cloud-backup",
                daemon=True,
            )
            self._worker_thread = thread
            thread.start()
            return {"status": "started"}

    def start_restore(self, backup_name: str | None = None) -> dict[str, str]:
        if backup_name is not None:
            if type(backup_name) is not str or not BACKUP_NAME_RE.fullmatch(backup_name):
                raise KnowledgeCloudBackupError("云端备份文件名格式无效。")
        if not self._auth_checker():
            raise CloudAuthError(
                "尚未连接交大云盘；请先登录校园账号或在“系统设置 → 交大云盘”配置 UserToken。"
            )
        with self._lock:
            if self._closed:
                raise KnowledgeCloudBackupError("应用正在关闭，无法启动知识库恢复。")
            if self._restore_job["status"] == "running":
                return {"status": "already_running"}
            if self._backup_job["status"] == "running":
                raise KnowledgeCloudBackupError("正在执行知识库备份，请等待完成后再恢复。")
            self._cancel.clear()
            self._restore_job = {
                "status": "running",
                "phase": "discovering",
                "message": "正在查找云端知识库备份…",
                "done": 0,
                "total": 0,
                "current_file": backup_name,
                "started_at": self._now_iso(),
                "finished_at": None,
                "result": None,
                "error": None,
            }
            thread = threading.Thread(
                target=self._run_restore_worker,
                args=(backup_name,),
                name="sjtu-kb-cloud-restore",
                daemon=True,
            )
            self._worker_thread = thread
            thread.start()
            return {"status": "started"}

    def _collect_backup_files(self, km_root: Path) -> list[tuple[str, Path]]:
        if not km_root.exists():
            raise KnowledgeCloudBackupError("本地知识库目录“Knowledge Markdown”尚不存在，无法创建备份。")
        if km_root.is_symlink():
            raise KnowledgeCloudBackupError("本地知识库目录不能是符号链接。")
        if not km_root.is_dir():
            raise KnowledgeCloudBackupError("本地知识库路径不是目录。")
        candidates: list[tuple[str, Path]] = []
        for top_name in sorted(ALLOWED_RESTORE_ROOTS):
            sub = km_root / top_name
            if not sub.exists() or sub.is_symlink() or not sub.is_dir():
                continue
            for folder, directories, files in os.walk(sub, followlinks=False):
                if self._cancel.is_set():
                    raise KnowledgeCloudBackupError("知识库备份已取消。")
                directories[:] = sorted(
                    d
                    for d in directories
                    if not _is_excluded_name(d) and not (Path(folder) / d).is_symlink()
                )
                folder_path = Path(folder)
                for name in sorted(files):
                    if _is_excluded_name(name):
                        continue
                    file_path = folder_path / name
                    if file_path.is_symlink():
                        continue
                    rel = file_path.relative_to(km_root).as_posix()
                    rel_parts = PurePosixPath(rel).parts
                    if not _is_included_relpath(rel_parts):
                        continue
                    candidates.append((rel, file_path))
                    if len(candidates) > MAX_BACKUP_FILES:
                        raise KnowledgeCloudBackupError(
                            f"待备份文件数量超过上限（{MAX_BACKUP_FILES}）。"
                        )
        return candidates

    def _snapshot_top_manifests(self, km_root: Path) -> dict[str, bytes]:
        snapshots: dict[str, bytes] = {}

        def read_all() -> None:
            for rel in TOP_LEVEL_MANIFESTS:
                target = _safe_km_path(km_root, rel)
                if target.exists() and not target.is_symlink() and target.is_file():
                    try:
                        snapshots[rel] = _read_regular_bytes(target, MAX_SINGLE_FILE_BYTES)
                    except OSError:
                        continue

        try:
            with target_lock(km_root, wait_timeout=2.0):
                read_all()
        except KnowledgeTargetBusy:
            read_all()
        return snapshots

    def _run_backup_worker(self) -> None:
        temp_zip_path: Path | None = None
        provider: CloudStorageProvider | None = None
        try:
            _, km_root = self._km_root()
            _assert_safe_ancestor_chain(km_root)
            candidates = self._collect_backup_files(km_root)
            if not candidates:
                raise KnowledgeCloudBackupError("本地知识库暂无可备份的编译输出或系统清单。")

            self._update_job(
                "backup",
                phase="packaging",
                message="正在打包知识库文件…",
                done=0,
                total=len(candidates),
            )
            snapshots = self._snapshot_top_manifests(km_root)
            course_metadata = _sanitize_course_metadata(self._metadata_getter())

            fd, temp_name = tempfile.mkstemp(prefix="sjtu-kb-backup-", suffix=".zip")
            os.close(fd)
            temp_zip_path = Path(temp_name)
            self._track_temp(temp_zip_path)

            manifest_files: dict[str, dict[str, Any]] = {}
            raw_bytes = 0
            processed = 0

            with zipfile.ZipFile(
                temp_zip_path, mode="w", compression=zipfile.ZIP_DEFLATED
            ) as zf:
                for rel, file_path in candidates:
                    if self._cancel.is_set():
                        raise KnowledgeCloudBackupError("知识库备份已取消。")
                    self._update_job("backup", done=processed, current_file=rel)
                    data: bytes | None = snapshots.get(rel)
                    if data is None:
                        try:
                            data = _read_regular_bytes(file_path, MAX_SINGLE_FILE_BYTES)
                        except FileNotFoundError:
                            processed += 1
                            continue
                        except OSError:
                            processed += 1
                            continue
                        except KnowledgeCloudBackupError as exc:
                            # Skip non-regular races that vanished/changed, but preserve explicit limit errors.
                            if "大小上限" in str(exc):
                                raise
                            processed += 1
                            continue
                    size = len(data)
                    if size > MAX_SINGLE_FILE_BYTES:
                        raise KnowledgeCloudBackupError(
                            f"单个文件超过备份上限（64 MiB）：{rel}"
                        )
                    if raw_bytes + size > MAX_BACKUP_RAW_BYTES:
                        raise KnowledgeCloudBackupError(
                            "待备份知识库总大小超过 512 MiB 上限。"
                        )
                    if len(manifest_files) >= MAX_BACKUP_FILES:
                        raise KnowledgeCloudBackupError(
                            f"待备份文件数量超过上限（{MAX_BACKUP_FILES}）。"
                        )
                    info = zipfile.ZipInfo(filename=rel)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    now_dt = self._now_utc()
                    if now_dt.year >= 1980:
                        info.date_time = (
                            now_dt.year,
                            now_dt.month,
                            now_dt.day,
                            now_dt.hour,
                            now_dt.minute,
                            now_dt.second,
                        )
                    zf.writestr(info, data)
                    manifest_files[rel] = {
                        "size": size,
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                    raw_bytes += size
                    processed += 1
                    self._update_job("backup", done=processed, current_file=rel)

                if not manifest_files:
                    raise KnowledgeCloudBackupError("本地知识库暂无可备份的有效文件。")

                manifest_payload = {
                    "schema_version": 1,
                    "kind": "sjtu_knowledge_base_backup",
                    "created_at": self._now_iso(),
                    "app_version": __version__,
                    "platform": sys.platform,
                    "file_count": len(manifest_files),
                    "total_bytes": raw_bytes,
                    "course_metadata": course_metadata,
                    "files": manifest_files,
                }
                manifest_bytes = json.dumps(
                    manifest_payload, ensure_ascii=False, indent=2
                ).encode("utf-8")
                zf.writestr(BACKUP_MANIFEST_NAME, manifest_bytes)

            archive_size = temp_zip_path.stat().st_size
            if archive_size > self._max_archive_bytes:
                raise KnowledgeCloudBackupError("生成的备份压缩包超过 512 MiB 上限。")

            archive_digest = hashlib.sha256()
            with temp_zip_path.open("rb") as hash_stream:
                for chunk in iter(lambda: hash_stream.read(256 * 1024), b""):
                    archive_digest.update(chunk)
            archive_sha256 = archive_digest.hexdigest()

            stamp = self._now_utc().strftime("%Y%m%dT%H%M%SZ")
            remote_name = f"sjtu-knowledge-backup-{stamp}-{uuid.uuid4().hex[:8]}.zip"
            remote_path = REMOTE_KB_FOLDER + (remote_name,)

            self._update_job(
                "backup",
                phase="uploading",
                message="正在上传到交大云盘“交大学习助手”…",
                done=0,
                total=archive_size,
                current_file=remote_name,
            )

            provider = self._provider_factory()
            self._ensure_remote_folder(provider)

            def on_upload_progress(uploaded_bytes: int) -> None:
                self._update_job("backup", done=uploaded_bytes, total=archive_size)

            with temp_zip_path.open("rb") as stream:
                reader = _ProgressReader(
                    stream, archive_size, on_upload_progress, self._cancel
                )
                if archive_size <= self._simple_upload_limit:
                    provider.simple_upload(remote_path, reader, overwrite=False)
                else:
                    provider.multipart_upload(
                        remote_path,
                        reader,
                        overwrite=False,
                        chunk_size=MULTIPART_CHUNK_SIZE,
                    )

            finished_at = self._now_iso()
            result = {
                "remote_path": list(remote_path),
                "file_name": remote_name,
                "size": archive_size,
                "file_count": len(manifest_files),
                "raw_bytes": raw_bytes,
                "sha256": archive_sha256,
                "finished_at": finished_at,
            }
            self._invalidate_caches()
            self._update_job(
                "backup",
                status="completed",
                phase="finished",
                message="知识库已备份到交大云盘。",
                done=archive_size,
                total=archive_size,
                current_file=remote_name,
                finished_at=finished_at,
                result=result,
                error=None,
            )
        except CloudTimeoutError:
            self._update_job(
                "backup",
                status="failed",
                phase="failed",
                message="交大云盘上传或确认超时。",
                finished_at=self._now_iso(),
                error="交大云盘上传或确认超时，请稍后刷新备份列表确认是否成功或重试。",
            )
        except Exception as exc:
            self._update_job(
                "backup",
                status="failed",
                phase="failed",
                message="知识库云盘备份失败。",
                finished_at=self._now_iso(),
                error=sanitize_public_text(exc),
            )
        finally:
            if provider is not None:
                self._close_provider(provider)
            if temp_zip_path is not None:
                self._cleanup_temp(temp_zip_path)

    @staticmethod
    def _ensure_remote_folder(provider: CloudStorageProvider) -> None:
        try:
            info = provider.get_info(REMOTE_KB_FOLDER)
            if not info.is_directory:
                raise KnowledgeCloudBackupError(
                    "云盘根目录存在同名文件“交大学习助手”，无法作为备份目录。"
                )
            return
        except CloudNotFoundError:
            pass
        ensure = getattr(provider, "ensure_directory", None)
        try:
            if callable(ensure):
                ensure(REMOTE_KB_FOLDER)
            else:
                provider.create_directory(REMOTE_KB_FOLDER)
        except CloudConflictError as exc:
            raise KnowledgeCloudBackupError(
                "云盘根目录存在同名文件“交大学习助手”，无法作为备份目录。"
            ) from exc
        info = provider.get_info(REMOTE_KB_FOLDER)
        if not info.is_directory:
            raise KnowledgeCloudBackupError(
                "云盘根目录存在同名文件“交大学习助手”，无法作为备份目录。"
            )

    def _run_restore_worker(self, requested_name: str | None) -> None:
        temp_zip_path: Path | None = None
        provider: CloudStorageProvider | None = None
        try:
            provider = self._provider_factory()
            chosen_name = requested_name
            if chosen_name is None:
                backups = self._list_remote_backups(provider)
                if not backups:
                    raise KnowledgeCloudBackupError(
                        "交大云盘“交大学习助手”文件夹中暂无知识库备份。"
                    )
                chosen_name = backups[0]["name"]

            remote_path = REMOTE_KB_FOLDER + (chosen_name,)
            info = provider.get_info(remote_path)
            if info.is_directory or (
                info.size is not None and info.size > self._max_archive_bytes
            ):
                raise KnowledgeCloudBackupError(
                    "云端备份文件超过大小上限或类型无效，已拒绝下载。"
                )

            expected_download_size = info.size
            self._update_job(
                "restore",
                phase="downloading",
                message="正在从交大云盘下载备份…",
                done=0,
                total=expected_download_size or 0,
                current_file=chosen_name,
            )

            fd, temp_name = tempfile.mkstemp(prefix="sjtu-kb-restore-", suffix=".zip")
            temp_zip_path = Path(temp_name)
            self._track_temp(temp_zip_path)
            bytes_read = 0
            try:
                with os.fdopen(fd, "wb") as output:
                    for chunk in provider.download_stream(
                        remote_path, chunk_size=DOWNLOAD_CHUNK_SIZE
                    ):
                        if self._cancel.is_set():
                            raise KnowledgeCloudBackupError("知识库恢复已取消。")
                        if not isinstance(chunk, bytes):
                            raise KnowledgeCloudBackupError("云端下载流返回了无效数据。")
                        if bytes_read + len(chunk) > self._max_archive_bytes:
                            raise KnowledgeCloudBackupError(
                                "云端备份文件超过大小上限，已中止下载。"
                            )
                        output.write(chunk)
                        bytes_read += len(chunk)
                        self._update_job(
                            "restore",
                            done=bytes_read,
                            total=expected_download_size or bytes_read,
                        )
                    output.flush()
                    os.fsync(output.fileno())
            except BaseException:
                raise
            finally:
                self._close_provider(provider)
                provider = None

            if expected_download_size is not None and bytes_read != expected_download_size:
                raise KnowledgeCloudBackupError(
                    "下载的备份文件大小与云端记录不一致，已中止恢复。"
                )

            self._update_job(
                "restore",
                phase="verifying",
                message="正在校验备份完整性与路径安全…",
                done=0,
                total=0,
                current_file=BACKUP_MANIFEST_NAME,
            )
            manifest, content_entries = self._verify_archive(temp_zip_path)

            self._update_job(
                "restore",
                phase="restoring",
                message="正在安全合并与恢复本地知识库…",
                done=0,
                total=len(content_entries),
                current_file=None,
            )
            summary = self._apply_restore(
                temp_zip_path, chosen_name, manifest, content_entries
            )
            self._invalidate_caches()
            try:
                self._on_restored()
            except Exception:
                pass
            self._update_job(
                "restore",
                status="completed",
                phase="finished",
                message="知识库已从交大云盘恢复完成。",
                done=len(content_entries),
                total=len(content_entries),
                current_file=chosen_name,
                finished_at=summary["finished_at"],
                result=summary,
                error=None,
            )
        except Exception as exc:
            self._update_job(
                "restore",
                status="failed",
                phase="failed",
                message="知识库云盘恢复失败。",
                finished_at=self._now_iso(),
                error=sanitize_public_text(exc),
            )
        finally:
            if provider is not None:
                self._close_provider(provider)
            if temp_zip_path is not None:
                self._cleanup_temp(temp_zip_path)

    def _verify_archive(
        self, zip_path: Path
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        try:
            zf_cm = zipfile.ZipFile(zip_path, "r")
        except (zipfile.BadZipFile, OSError) as exc:
            raise KnowledgeCloudBackupError("云端备份文件损坏或不是有效的 ZIP 压缩包。") from exc

        with zf_cm as zf:
            infos = zf.infolist()
            manifest_infos: list[zipfile.ZipInfo] = []
            content_infos: dict[str, zipfile.ZipInfo] = {}

            for zi in infos:
                if self._cancel.is_set():
                    raise KnowledgeCloudBackupError("知识库恢复已取消。")
                mode = (zi.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(mode):
                    raise KnowledgeCloudBackupError("备份压缩包包含符号链接，已拒绝恢复。")
                if zi.filename == BACKUP_MANIFEST_NAME:
                    if zi.is_dir():
                        raise KnowledgeCloudBackupError("备份清单条目无效。")
                    manifest_infos.append(zi)
                    continue
                if zi.is_dir():
                    raw_dir = zi.filename.rstrip("/")
                    if raw_dir:
                        _validate_archive_entry_path(raw_dir + "/placeholder")
                    continue
                _validate_archive_entry_path(zi.filename)
                if zi.filename in content_infos:
                    raise KnowledgeCloudBackupError("备份压缩包包含重复文件路径，已拒绝恢复。")
                content_infos[zi.filename] = zi

            if len(manifest_infos) != 1:
                raise KnowledgeCloudBackupError("备份压缩包缺少或包含重复的 BACKUP_MANIFEST.json。")
            if len(content_infos) > MAX_BACKUP_FILES:
                raise KnowledgeCloudBackupError("备份压缩包文件数量超过安全上限。")

            manifest_bytes = self._read_zip_entry_bounded(
                zf, manifest_infos[0], MAX_MANIFEST_BYTES
            )
            try:
                manifest = json.loads(manifest_bytes.decode("utf-8"))
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise KnowledgeCloudBackupError("BACKUP_MANIFEST.json 格式损坏。") from exc

            if (
                not isinstance(manifest, dict)
                or manifest.get("schema_version") != 1
                or manifest.get("kind") != "sjtu_knowledge_base_backup"
                or not isinstance(manifest.get("files"), dict)
            ):
                raise KnowledgeCloudBackupError("BACKUP_MANIFEST.json 版本或结构不受支持。")

            declared = manifest["files"]
            if len(declared) > MAX_BACKUP_FILES:
                raise KnowledgeCloudBackupError("BACKUP_MANIFEST.json 声明文件数量超过上限。")
            if set(declared.keys()) != set(content_infos.keys()):
                raise KnowledgeCloudBackupError("备份内容与 BACKUP_MANIFEST.json 清单不一致。")

            total_raw_bytes = 0
            verified_entries: dict[str, dict[str, Any]] = {}
            total_count = len(content_infos)
            self._update_job("restore", done=0, total=total_count)

            for index, (rel, zi) in enumerate(sorted(content_infos.items()), start=1):
                if self._cancel.is_set():
                    raise KnowledgeCloudBackupError("知识库恢复已取消。")
                meta = declared[rel]
                if (
                    not isinstance(meta, dict)
                    or type(meta.get("size")) is not int
                    or meta["size"] < 0
                    or meta["size"] > MAX_SINGLE_FILE_BYTES
                    or type(meta.get("sha256")) is not str
                    or not re.fullmatch(r"[0-9a-f]{64}", meta["sha256"])
                ):
                    raise KnowledgeCloudBackupError(f"备份清单元数据无效：{rel}")
                remaining_raw = MAX_BACKUP_RAW_BYTES - total_raw_bytes
                entry_limit = min(MAX_SINGLE_FILE_BYTES, remaining_raw)
                actual_size, actual_sha256 = self._stream_hash_zip_entry(
                    zf, zi, entry_limit
                )
                if actual_size != meta["size"] or actual_sha256 != meta["sha256"]:
                    raise KnowledgeCloudBackupError(f"备份文件校验和或大小不匹配：{rel}")
                total_raw_bytes += actual_size
                verified_entries[rel] = {
                    "size": actual_size,
                    "sha256": actual_sha256,
                }
                self._update_job("restore", done=index, total=total_count, current_file=rel)

            return manifest, verified_entries

    def _read_zip_entry_bounded(
        self, zf: zipfile.ZipFile, zi: zipfile.ZipInfo, maximum: int
    ) -> bytes:
        chunks: list[bytes] = []
        total = 0
        with zf.open(zi, "r") as stream:
            while True:
                if self._cancel.is_set():
                    raise KnowledgeCloudBackupError("知识库恢复已取消。")
                chunk = stream.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > maximum:
                    raise KnowledgeCloudBackupError("备份压缩包解压体积超过安全上限。")
                chunks.append(chunk)
        return b"".join(chunks)

    def _stream_hash_zip_entry(
        self, zf: zipfile.ZipFile, zi: zipfile.ZipInfo, maximum: int
    ) -> tuple[int, str]:
        digest = hashlib.sha256()
        total = 0
        with zf.open(zi, "r") as stream:
            while True:
                if self._cancel.is_set():
                    raise KnowledgeCloudBackupError("知识库恢复已取消。")
                chunk = stream.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > maximum:
                    raise KnowledgeCloudBackupError("备份压缩包解压体积超过安全上限（Zip Bomb 保护）。")
                digest.update(chunk)
        return total, digest.hexdigest()

    def _existing_local_relpaths(self, km_root: Path) -> set[str]:
        existing: set[str] = set()
        if not km_root.exists() or not km_root.is_dir():
            return existing
        for top_name in sorted(ALLOWED_RESTORE_ROOTS):
            sub = km_root / top_name
            if not sub.exists() or sub.is_symlink() or not sub.is_dir():
                continue
            for folder, directories, files in os.walk(sub, followlinks=False):
                directories[:] = sorted(
                    d
                    for d in directories
                    if not _is_excluded_name(d) and not (Path(folder) / d).is_symlink()
                )
                folder_path = Path(folder)
                for name in sorted(files):
                    if _is_excluded_name(name):
                        continue
                    file_path = folder_path / name
                    if file_path.is_symlink():
                        continue
                    existing.add(file_path.relative_to(km_root).as_posix())
        return existing

    def _apply_restore(
        self,
        zip_path: Path,
        backup_name: str,
        manifest: dict[str, Any],
        content_entries: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        archive_root, km_root = self._km_root()
        _ensure_safe_dir(archive_root)
        _ensure_safe_dir(km_root)
        _ensure_safe_dir(km_root / "99_System")

        stamp = self._now_utc().strftime("%Y%m%dT%H%M%SZ")
        conflict_dir_rel = f".restore-conflicts/{stamp}-{uuid.uuid4().hex[:8]}"
        manifest_course_meta = _sanitize_course_metadata(manifest.get("course_metadata"))

        restored_files = 0
        unchanged_files = 0
        conflicted_files = 0
        preserved_local_files = 0

        def backup_conflict(rel: str, local_path: Path) -> bytes:
            local_bytes = _read_regular_bytes(local_path, MAX_SINGLE_FILE_BYTES)
            conflict_target = km_root / conflict_dir_rel / PurePosixPath(rel)
            _atomic_write_bytes(conflict_target, local_bytes)
            if conflict_target.stat().st_size != len(local_bytes):
                raise KnowledgeCloudBackupError(f"冲突备份文件写入校验失败：{rel}")
            return local_bytes

        with self._pause_sync_context():
            with target_lock(km_root, wait_timeout=5.0):
                local_relpaths = self._existing_local_relpaths(km_root)
                preserved_local_files = len(
                    local_relpaths - set(content_entries.keys()) - {"99_System/Course-Sync.json", "99_System/Course-Wiki.json"}
                )

                with zipfile.ZipFile(zip_path, "r") as zf:
                    regular_rels = [
                        rel
                        for rel in sorted(content_entries)
                        if rel not in {"99_System/Course-Sync.json", "99_System/Course-Wiki.json"}
                    ]
                    done_count = 0
                    total_count = len(content_entries)

                    for rel in regular_rels:
                        if self._cancel.is_set():
                            raise KnowledgeCloudBackupError("知识库恢复已取消。")
                        target_path = _safe_km_path(km_root, rel)
                        expected_sha = content_entries[rel]["sha256"]
                        if target_path.exists() or target_path.is_symlink():
                            if target_path.is_symlink() or target_path.is_dir():
                                raise KnowledgeCloudBackupError(
                                    f"本地目标路径类型冲突，无法恢复：{rel}"
                                )
                            local_bytes = _read_regular_bytes(target_path, MAX_SINGLE_FILE_BYTES)
                            if hashlib.sha256(local_bytes).hexdigest() == expected_sha:
                                unchanged_files += 1
                            else:
                                backup_conflict(rel, target_path)
                                entry_bytes = self._read_zip_entry_bounded(
                                    zf, zf.getinfo(rel), MAX_SINGLE_FILE_BYTES
                                )
                                _atomic_write_bytes(target_path, entry_bytes)
                                conflicted_files += 1
                        else:
                            entry_bytes = self._read_zip_entry_bounded(
                                zf, zf.getinfo(rel), MAX_SINGLE_FILE_BYTES
                            )
                            _atomic_write_bytes(target_path, entry_bytes)
                            restored_files += 1
                        done_count += 1
                        self._update_job(
                            "restore", done=done_count, total=total_count, current_file=rel
                        )

                    # Merge & normalize 99_System/Course-Sync.json
                    sync_rel = "99_System/Course-Sync.json"
                    sync_target = _safe_km_path(km_root, sync_rel)
                    backup_sync_bytes: bytes | None = None
                    if sync_rel in content_entries:
                        backup_sync_bytes = self._read_zip_entry_bounded(
                            zf, zf.getinfo(sync_rel), MAX_MANIFEST_BYTES
                        )
                    sync_outcome = self._merge_course_sync_manifest(
                        archive_root=archive_root,
                        sync_target=sync_target,
                        backup_sync_bytes=backup_sync_bytes,
                        course_metadata=manifest_course_meta,
                        backup_conflict_fn=lambda p: backup_conflict(sync_rel, p),
                    )
                    if sync_rel in content_entries:
                        if sync_outcome == "conflicted":
                            conflicted_files += 1
                        elif sync_outcome == "unchanged":
                            unchanged_files += 1
                        else:
                            restored_files += 1
                        done_count += 1
                        self._update_job(
                            "restore", done=done_count, total=total_count, current_file=sync_rel
                        )

                    # Merge 99_System/Course-Wiki.json
                    wiki_rel = "99_System/Course-Wiki.json"
                    if wiki_rel in content_entries:
                        wiki_target = _safe_km_path(km_root, wiki_rel)
                        backup_wiki_bytes = self._read_zip_entry_bounded(
                            zf, zf.getinfo(wiki_rel), MAX_MANIFEST_BYTES
                        )
                        wiki_outcome = self._merge_course_wiki_manifest(
                            wiki_target=wiki_target,
                            backup_wiki_bytes=backup_wiki_bytes,
                            backup_conflict_fn=lambda p: backup_conflict(wiki_rel, p),
                        )
                        if wiki_outcome == "conflicted":
                            conflicted_files += 1
                        elif wiki_outcome == "unchanged":
                            unchanged_files += 1
                        else:
                            restored_files += 1
                        done_count += 1
                        self._update_job(
                            "restore", done=done_count, total=total_count, current_file=wiki_rel
                        )

        return {
            "backup_name": backup_name,
            "restored_files": restored_files,
            "unchanged_files": unchanged_files,
            "conflicted_files": conflicted_files,
            "preserved_local_files": preserved_local_files,
            "conflict_backup_relpath": conflict_dir_rel if conflicted_files > 0 else None,
            "finished_at": self._now_iso(),
        }

    def _merge_course_sync_manifest(
        self,
        *,
        archive_root: Path,
        sync_target: Path,
        backup_sync_bytes: bytes | None,
        course_metadata: dict[str, dict[str, str]],
        backup_conflict_fn: Callable[[Path], bytes],
    ) -> str:
        today_str = self._now_utc().date().isoformat()
        local_data: dict[str, Any] | None = None
        local_bytes: bytes | None = None

        if sync_target.exists() or sync_target.is_symlink():
            if sync_target.is_symlink() or sync_target.is_dir():
                raise KnowledgeCloudBackupError("本地 Course-Sync.json 路径类型冲突。")
            local_bytes = _read_regular_bytes(sync_target, MAX_MANIFEST_BYTES)
            try:
                parsed = json.loads(local_bytes.decode("utf-8"))
                if isinstance(parsed, dict):
                    local_data = parsed
            except (ValueError, UnicodeError, RecursionError):
                local_data = None

        backup_data: dict[str, Any] | None = None
        if backup_sync_bytes is not None:
            try:
                parsed_backup = json.loads(backup_sync_bytes.decode("utf-8"))
                if isinstance(parsed_backup, dict):
                    backup_data = parsed_backup
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise KnowledgeCloudBackupError("备份中的 Course-Sync.json 格式无效。") from exc
        elif local_data is not None and local_data.get("source_root") == str(archive_root):
            # Archive had no Course-Sync.json and local already has a valid normalized one.
            return "unchanged"

        def valid_quota(candidate: Any) -> dict[str, Any] | None:
            if (
                isinstance(candidate, dict)
                and type(candidate.get("day")) is str
                and type(candidate.get("used")) is int
                and candidate["used"] >= 0
            ):
                return {"day": candidate["day"], "used": candidate["used"]}
            return None

        quota = (
            valid_quota(local_data.get("quota") if local_data else None)
            or valid_quota(backup_data.get("quota") if backup_data else None)
            or {"day": today_str, "used": 0}
        )

        merged_items: dict[str, dict[str, Any]] = {}
        if local_data and isinstance(local_data.get("items"), dict):
            for rel, item in local_data["items"].items():
                if type(rel) is str and isinstance(item, dict):
                    merged_items[rel] = copy.deepcopy(item)

        missing_original_for_any = False
        if backup_data and isinstance(backup_data.get("items"), dict):
            for rel, b_item in backup_data["items"].items():
                if type(rel) is not str or not isinstance(b_item, dict):
                    continue
                item = copy.deepcopy(b_item)
                if rel in course_metadata:
                    item["restored_course_metadata"] = dict(course_metadata[rel])
                original_exists = False
                try:
                    posix = PurePosixPath(rel)
                    if (
                        not posix.is_absolute()
                        and "\\" not in rel
                        and "\x00" not in rel
                        and not any(part in {".", "..", ""} for part in posix.parts)
                    ):
                        candidate = archive_root.joinpath(*posix.parts)
                        if (
                            candidate.is_relative_to(archive_root)
                            and not candidate.is_symlink()
                            and candidate.is_file()
                        ):
                            original_exists = True
                except (OSError, ValueError):
                    original_exists = False
                if original_exists:
                    item.pop("restored_from_cloud", None)
                else:
                    missing_original_for_any = True
                    item["restored_from_cloud"] = True
                merged_items[rel] = item

        if (
            local_bytes is not None
            and backup_sync_bytes is not None
            and local_bytes == backup_sync_bytes
            and local_data is not None
            and local_data.get("source_root") == str(archive_root)
            and not missing_original_for_any
        ):
            return "unchanged"

        merged = {
            "version": 1,
            "source_root": str(archive_root),
            "items": merged_items,
            "quota": quota,
        }
        encoded = (json.dumps(merged, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if local_bytes is not None and encoded == local_bytes:
            return "unchanged"

        conflicted = False
        if (
            local_bytes is not None
            and backup_sync_bytes is not None
            and local_bytes != backup_sync_bytes
        ):
            backup_conflict_fn(sync_target)
            conflicted = True

        _atomic_write_bytes(sync_target, encoded)
        if conflicted:
            return "conflicted"
        if local_bytes is not None and local_bytes == backup_sync_bytes:
            return "unchanged"
        return "restored"

    def _merge_course_wiki_manifest(
        self,
        *,
        wiki_target: Path,
        backup_wiki_bytes: bytes,
        backup_conflict_fn: Callable[[Path], bytes],
    ) -> str:
        try:
            backup_data = json.loads(backup_wiki_bytes.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise KnowledgeCloudBackupError("备份中的 Course-Wiki.json 格式无效。") from exc
        if (
            not isinstance(backup_data, dict)
            or backup_data.get("version") != 1
            or not isinstance(backup_data.get("courses"), dict)
        ):
            raise KnowledgeCloudBackupError("备份中的 Course-Wiki.json 结构无效。")

        local_courses: dict[str, Any] = {}
        local_bytes: bytes | None = None
        if wiki_target.exists() or wiki_target.is_symlink():
            if wiki_target.is_symlink() or wiki_target.is_dir():
                raise KnowledgeCloudBackupError("本地 Course-Wiki.json 路径类型冲突。")
            local_bytes = _read_regular_bytes(wiki_target, MAX_MANIFEST_BYTES)
            if local_bytes == backup_wiki_bytes:
                return "unchanged"
            try:
                local_data = json.loads(local_bytes.decode("utf-8"))
                if isinstance(local_data, dict) and isinstance(local_data.get("courses"), dict):
                    local_courses = copy.deepcopy(local_data["courses"])
            except (ValueError, UnicodeError, RecursionError):
                local_courses = {}

        merged_courses = dict(local_courses)
        for cid, record in backup_data["courses"].items():
            if type(cid) is str and isinstance(record, dict):
                restored_record = copy.deepcopy(record)
                restored_record["restored_from_cloud"] = True
                merged_courses[cid] = restored_record

        merged = {
            "version": 1,
            "contract": backup_data.get("contract") or "course-wiki-v1",
            "courses": merged_courses,
        }
        encoded = (json.dumps(merged, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if local_bytes is not None and encoded == local_bytes:
            return "unchanged"

        conflicted = False
        if local_bytes is not None:
            backup_conflict_fn(wiki_target)
            conflicted = True

        _atomic_write_bytes(wiki_target, encoded)
        return "conflicted" if conflicted else "restored"

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._cancel.set()
            thread = self._worker_thread
            temps = list(self._active_temp_files)
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=2.0)
        for path in temps:
            self._cleanup_temp(path)
