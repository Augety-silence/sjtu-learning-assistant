"""SQLite integrity checks, rotating snapshots, and startup recovery."""

from __future__ import annotations

import gzip
import hashlib
import shutil
import tempfile
import zlib
import os
import sqlite3
import time

if os.name == "nt":
    import msvcrt
else:
    import fcntl
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator, Literal

SQLITE_BACKUP_COUNT = 3
SQLITE_MAINTENANCE_INTERVAL_SECONDS = 24 * 60 * 60
SQLITE_TIMEOUT_SECONDS = 5.0
_IS_WINDOWS = os.name == "nt"
_WINDOWS_TRANSIENT_REPLACE_ERRORS = frozenset({5, 32, 33})
_WINDOWS_REPLACE_RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4)
_SQLITE_CORRUPTION_CODES = {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}


class SQLiteRecoveryError(RuntimeError):
    """Raised when SQLite maintenance cannot complete safely."""


@dataclass(frozen=True)
class SQLiteRecoveryResult:
    status: Literal["new", "healthy", "restored", "rebuilt"]
    backup_index: int | None = None

    @property
    def requires_notice(self) -> bool:
        return self.status in {"restored", "rebuilt"}

    def user_message(self) -> str:
        if self.status == "restored":
            return (
                "检测到本地数据库损坏，已从最近可用快照恢复。"
                "部分本地状态可能回退，请核对后重新同步。"
            )
        if self.status == "rebuilt":
            return (
                "检测到本地数据库损坏且没有可用快照，已隔离原文件并重建数据库。"
                "请重新同步课程数据；原文件仍保留以便人工恢复。"
            )
        return ""


def sqlite_backup_paths(database_path: Path, *, keep: int = SQLITE_BACKUP_COUNT) -> tuple[Path, ...]:
    if keep < 1:
        raise ValueError("SQLite 备份数量必须至少为 1。")
    return tuple(
        database_path.with_name(f"{database_path.name}.backup-{index}.gz")
        for index in range(1, keep + 1)
    )


@contextmanager
def snapshot_database(path: Path):
    """Read both legacy SQLite snapshots and compressed slots, including mixed rotations."""
    if path.suffix != ".gz":
        yield path
        return
    if not path.exists():
        yield path.with_suffix("")
        return
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".snapshot-") as folder:
        target = Path(folder) / "snapshot.db"
        try:
            with gzip.open(path, "rb") as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
        except (gzip.BadGzipFile, EOFError, zlib.error):
            yield None
            return
        yield target


def _compress_verified(source: Path, target: Path):
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=".backup-", suffix=".gz")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            with source.open("rb") as raw, gzip.GzipFile(fileobj=stream, mode="wb", compresslevel=3) as archive:
                shutil.copyfileobj(raw, archive, 1024 * 1024)
            stream.flush()
            os.fsync(stream.fileno())
        with gzip.open(temporary, "rb") as check, source.open("rb") as raw:
            if hashlib.file_digest(check, "sha256").digest() != hashlib.file_digest(raw, "sha256").digest():
                raise SQLiteRecoveryError("快照压缩校验失败。")
        stamp = source.stat().st_mtime_ns
        os.utime(temporary, ns=(stamp, stamp))
        _replace_file(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _migrate_snapshots_locked(database: Path, keep: int):
    for target in sqlite_backup_paths(database, keep=keep):
        legacy = target.with_suffix("")
        if not legacy.is_file() or legacy.is_symlink() or target.is_symlink():
            continue
        if not target.exists() and check_sqlite_integrity(legacy, full=True):
            _compress_verified(legacy, target)
            legacy.unlink()


def _sqlite_uri(path: Path) -> str:
    uri = path.expanduser().resolve().as_uri()
    # Windows UNC（含 resolve() 展开的映射盘/重定向 AppData）会得到
    # file://server/share/...；SQLite 只接受空或 localhost 的 authority，
    # 否则报 "invalid uri authority"。改写为 file:////server/share/...。
    if uri.startswith("file://") and not uri.startswith("file:///"):
        uri = "file:////" + uri[len("file://"):]
    return f"{uri}?mode=ro"


def _database_sidecars(database_path: Path) -> tuple[Path, Path]:
    return (
        database_path.with_name(f"{database_path.name}-wal"),
        database_path.with_name(f"{database_path.name}-shm"),
    )


@contextmanager
def sqlite_maintenance_lock(database_path: Path) -> Iterator[None]:
    lock_path = database_path.with_name(f"{database_path.name}.maintenance.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(lock_path.parent, 0o700)
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    locked = False
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(descriptor, 0o600)
        if os.name == "nt":
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"\0")
            os.lseek(descriptor, 0, os.SEEK_SET)
            try:
                # LK_LOCK gives up with OSError after ~10 one-second retries.
                msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)
            except OSError as exc:
                raise SQLiteRecoveryError(
                    "另一个学习助手进程正在维护本地数据库，请稍后重试。"
                ) from exc
        else:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        locked = True
        yield
    finally:
        if locked:
            if os.name == "nt":
                os.lseek(descriptor, 0, os.SEEK_SET)
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def _integrity_failure_marker(database_path: Path) -> Path:
    return database_path.with_name(f"{database_path.name}.integrity-failed")


def _clear_integrity_failure_marker(database_path: Path) -> None:
    try:
        _integrity_failure_marker(database_path).unlink(missing_ok=True)
    except OSError:
        pass


def _is_corruption_error(error: sqlite3.DatabaseError) -> bool:
    # sqlite3 exposes the *extended* code (e.g. SQLITE_CORRUPT_INDEX = 779);
    # the primary code lives in the low 8 bits.
    code = getattr(error, "sqlite_errorcode", None)
    return isinstance(code, int) and (code & 0xFF) in _SQLITE_CORRUPTION_CODES


def _run_integrity_check(database_path: Path, *, full: bool) -> bool:
    path = database_path.expanduser()
    pragma = "PRAGMA integrity_check" if full else "PRAGMA quick_check"
    try:
        with closing(
            sqlite3.connect(
                _sqlite_uri(path),
                uri=True,
                timeout=SQLITE_TIMEOUT_SECONDS,
            )
        ) as connection:
            rows = connection.execute(pragma).fetchall()
    except sqlite3.DatabaseError as exc:
        if _is_corruption_error(exc):
            return False
        raise SQLiteRecoveryError("暂时无法检查本地数据库，请稍后重试。") from exc
    except OSError as exc:
        raise SQLiteRecoveryError("暂时无法访问本地数据库，请检查磁盘和目录权限。") from exc
    return bool(rows) and all(str(row[0]).lower() == "ok" for row in rows)


def check_sqlite_integrity(database_path: Path, *, full: bool = False) -> bool:
    """Return whether an existing SQLite file passes an integrity check."""
    path = database_path.expanduser()
    if not path.exists() or path.stat().st_size == 0:
        return True
    with snapshot_database(path) as raw:
        return raw is not None and _run_integrity_check(raw, full=full)


def read_sqlite_schema_version(database_path: Path) -> str | None:
    """Read the desktop schema marker without mutating the database."""
    path = database_path.expanduser()
    if not path.exists() or path.stat().st_size == 0:
        return None
    if path.suffix == ".gz":
        with snapshot_database(path) as raw:
            return read_sqlite_schema_version(raw) if raw else None
    try:
        with closing(
            sqlite3.connect(
                _sqlite_uri(path),
                uri=True,
                timeout=SQLITE_TIMEOUT_SECONDS,
            )
        ) as connection:
            table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='desktop_schema_version'"
            ).fetchone()
            if table is None:
                return None
            row = connection.execute(
                "SELECT version FROM desktop_schema_version WHERE id=1"
            ).fetchone()
    except (OSError, sqlite3.DatabaseError):
        return None
    return str(row[0]) if row is not None else None


def _copy_with_sqlite_backup(source_path: Path, target_path: Path) -> None:
    target_path.unlink(missing_ok=True)
    try:
        with closing(
            sqlite3.connect(
                _sqlite_uri(source_path),
                uri=True,
                timeout=SQLITE_TIMEOUT_SECONDS,
            )
        ) as source, closing(
            sqlite3.connect(target_path, timeout=SQLITE_TIMEOUT_SECONDS)
        ) as target:
            source.backup(target)
            target.commit()
        os.chmod(target_path, 0o600)
    except (OSError, sqlite3.DatabaseError) as exc:
        target_path.unlink(missing_ok=True)
        raise SQLiteRecoveryError("无法创建本地数据库安全快照。") from exc


def _retry_windows_file_operation(operation: Callable[[], None]) -> None:
    if not _IS_WINDOWS:
        operation()
        return

    for delay in (*_WINDOWS_REPLACE_RETRY_DELAYS, None):
        try:
            operation()
            return
        except OSError as exc:
            if (
                getattr(exc, "winerror", None)
                not in _WINDOWS_TRANSIENT_REPLACE_ERRORS
                or delay is None
            ):
                raise
            time.sleep(delay)


def _replace_file(source: Path, target: Path) -> None:
    """Replace a file, retrying transient Windows sharing violations."""
    _retry_windows_file_operation(lambda: os.replace(source, target))


def _cleanup_temporary_database(path: Path) -> None:
    """Best-effort cleanup that never masks the primary database operation."""
    for temporary_file in (path, *_database_sidecars(path)):
        try:
            _retry_windows_file_operation(
                lambda temporary_file=temporary_file: temporary_file.unlink(
                    missing_ok=True
                )
            )
        except OSError:
            pass


def _rotate_backups(database_path: Path, temporary_path: Path, *, keep: int) -> Path:
    backups = sqlite_backup_paths(database_path, keep=keep)
    for index in range(len(backups) - 1, 0, -1):
        previous = backups[index - 1]
        if previous.exists():
            _replace_file(previous, backups[index])
    _replace_file(temporary_path, backups[0])
    os.chmod(backups[0], 0o600)
    return backups[0]


def _create_sqlite_backup_locked(
    path: Path,
    *,
    keep: int,
    minimum_interval_seconds: float,
) -> Path | None:
    _migrate_snapshots_locked(path, keep)
    newest = sqlite_backup_paths(path, keep=keep)[0]
    if (
        minimum_interval_seconds > 0
        and newest.exists()
        and datetime.now(timezone.utc).timestamp() - newest.stat().st_mtime
        < minimum_interval_seconds
    ):
        return newest
    if not check_sqlite_integrity(path):
        raise SQLiteRecoveryError("本地数据库完整性校验失败，未创建快照。")
    temporary_path = path.with_name(f"{path.name}.backup.tmp.{os.getpid()}")
    try:
        _copy_with_sqlite_backup(path, temporary_path)
        if not check_sqlite_integrity(temporary_path, full=True):
            raise SQLiteRecoveryError("新建的本地数据库快照未通过完整性校验。")
        compressed = temporary_path.with_name(temporary_path.name + ".gz")
        try:
            _compress_verified(temporary_path, compressed)
            return _rotate_backups(path, compressed, keep=keep)
        finally:
            compressed.unlink(missing_ok=True)
    finally:
        _cleanup_temporary_database(temporary_path)


def create_sqlite_backup(
    database_path: Path,
    *,
    keep: int = SQLITE_BACKUP_COUNT,
    minimum_interval_seconds: float = 0,
) -> Path | None:
    """Create a verified online backup and rotate older snapshots."""
    path = database_path.expanduser()
    if not path.exists() or path.stat().st_size == 0:
        return None
    with sqlite_maintenance_lock(path):
        return _create_sqlite_backup_locked(
            path,
            keep=keep,
            minimum_interval_seconds=minimum_interval_seconds,
         )


@contextmanager
def sqlite_migration_guard(
    database_path: Path,
) -> Iterator[Callable[[], bool]]:
    """Serialize schema changes and expose a lock-safe snapshot operation."""
    path = database_path.expanduser()
    with sqlite_maintenance_lock(path):
        def create_backup() -> bool:
            if not path.exists() or path.stat().st_size == 0:
                return False
            return (
                _create_sqlite_backup_locked(
                    path,
                    keep=SQLITE_BACKUP_COUNT,
                    minimum_interval_seconds=0,
                )
                is not None
            )

        yield create_backup


def _restore_from_backup_locked(database_path: Path, backup_path: Path) -> bool:
    if backup_path.suffix == ".gz":
        with snapshot_database(backup_path) as raw:
            return raw is not None and _restore_from_backup_locked(database_path, raw)
    if not backup_path.is_file() or not backup_path.stat().st_size or not check_sqlite_integrity(backup_path, full=True):
        return False
    temporary_path = database_path.with_name(f"{database_path.name}.restore.tmp.{os.getpid()}")
    try:
        _copy_with_sqlite_backup(backup_path, temporary_path)
        if not check_sqlite_integrity(temporary_path, full=True):
            return False
        for sidecar in _database_sidecars(database_path):
            _retry_windows_file_operation(
                lambda sidecar=sidecar: sidecar.unlink(missing_ok=True)
            )
        _replace_file(temporary_path, database_path)
        os.chmod(database_path, 0o600)
        return True
    finally:
        _cleanup_temporary_database(temporary_path)


def restore_latest_sqlite_backup(
    database_path: Path,
    *,
    keep: int = SQLITE_BACKUP_COUNT,
) -> int | None:
    """Restore the newest valid snapshot and return its one-based index."""
    path = database_path.expanduser()
    with sqlite_maintenance_lock(path):
        for index, backup_path in enumerate(sqlite_backup_paths(path, keep=keep), start=1):
            if _restore_from_backup_locked(path, backup_path):
                return index
    return None


def _quarantine_database_family(database_path: Path) -> None:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    moved: list[tuple[Path, Path]] = []
    try:
        for path in (database_path, *_database_sidecars(database_path)):
            if path.exists():
                quarantined = path.with_name(f"{path.name}.corrupt.{timestamp}")
                _replace_file(path, quarantined)
                moved.append((path, quarantined))
                os.chmod(quarantined, 0o600)
    except OSError:
        # A locked -wal (Windows) must not split the family: an orphan WAL is
        # discarded on the next open and committed pages would be lost.
        for original, quarantined in reversed(moved):
            try:
                _replace_file(quarantined, original)
            except OSError:
                pass
        raise


def _restore_after_quarantine_locked(path: Path) -> SQLiteRecoveryResult:
    """Restore the newest usable snapshot; keep the marker if restore errored."""
    for index, backup_path in enumerate(sqlite_backup_paths(path), start=1):
        try:
            restored = _restore_from_backup_locked(path, backup_path)
        except (OSError, SQLiteRecoveryError) as exc:
            # Stop here (do not fall back to an older snapshot) and keep the
            # marker so the next launch retries instead of treating the missing
            # file as a fresh install and later rotating empty snapshots over
            # the only good backups.
            raise SQLiteRecoveryError(
                "已隔离损坏的本地数据库，但暂时无法从快照恢复；请关闭占用文件的程序后重启应用。"
            ) from exc
        if restored:
            _clear_integrity_failure_marker(path)
            return SQLiteRecoveryResult(status="restored", backup_index=index)
    _clear_integrity_failure_marker(path)
    return SQLiteRecoveryResult(status="rebuilt")


def prepare_sqlite_database(database_path: Path) -> SQLiteRecoveryResult:
    """Validate a SQLite file before SQLAlchemy opens it and recover if needed."""
    path = database_path.expanduser()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    with sqlite_maintenance_lock(path):
        marker = _integrity_failure_marker(path)
        if not path.exists() or path.stat().st_size == 0:
            if not marker.exists():
                return SQLiteRecoveryResult(status="new")
            # A previous recovery quarantined the database but did not finish
            # restoring; move any leftover sidecars aside and retry.
            try:
                _quarantine_database_family(path)
            except OSError as exc:
                raise SQLiteRecoveryError("无法隔离损坏的本地数据库。") from exc
            return _restore_after_quarantine_locked(path)
        # quick_check skips index/UNIQUE checks; after a failed daily full check
        # the next launch must run the same full check or it never recovers.
        full = marker.exists()
        if check_sqlite_integrity(path, full=full):
            _clear_integrity_failure_marker(path)
            return SQLiteRecoveryResult(status="healthy")
        try:
            # Persist "recovery pending" before the family is moved away.
            marker.touch()
            _quarantine_database_family(path)
        except OSError as exc:
            raise SQLiteRecoveryError("无法隔离损坏的本地数据库。") from exc
        return _restore_after_quarantine_locked(path)


def maintain_sqlite_database(database_path: Path) -> Path | None:
    """Run a daily integrity check and create a rotating snapshot when due."""
    path = database_path.expanduser()
    with sqlite_maintenance_lock(path):
        _migrate_snapshots_locked(path, SQLITE_BACKUP_COUNT)
    newest = sqlite_backup_paths(path)[0]
    if (
        newest.exists()
        and datetime.now(timezone.utc).timestamp() - newest.stat().st_mtime
        < SQLITE_MAINTENANCE_INTERVAL_SECONDS
    ):
        return newest
    if not check_sqlite_integrity(path, full=True):
        _integrity_failure_marker(path).touch()
        raise SQLiteRecoveryError("本地数据库完整性校验失败，请重新启动应用以恢复。")
    snapshot = create_sqlite_backup(path)
    if snapshot:
        # Enable page relocation only with a verified snapshot available. SQLite
        # needs a one-time rebuild when switching an existing NONE database.
        with sqlite_maintenance_lock(path), closing(sqlite3.connect(path, timeout=1)) as connection:
            try:
                mode = connection.execute("PRAGMA auto_vacuum").fetchone()[0]
                if mode != 2:
                    if mode == 0 and shutil.disk_usage(path.parent).free < 3 * path.stat().st_size:
                        return snapshot
                    connection.execute("PRAGMA auto_vacuum=INCREMENTAL")
                    if mode == 0:
                        connection.execute("VACUUM")
                connection.execute("PRAGMA incremental_vacuum(2048)").fetchall()
            except sqlite3.OperationalError:
                # A busy database can defer optional reclamation to the next window.
                pass
    return snapshot
