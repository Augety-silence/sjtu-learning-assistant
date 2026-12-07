"""SQLite schema bootstrap and safe one-time PostgreSQL data import."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    func,
    inspect,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Connection

from sjtu_learning_assistant.database import (
    DATABASE_URL_ENV,
    DatabaseConfigError,
    create_database_engine,
    get_postgres_database_url,
    sqlite_database_path,
)
from sjtu_learning_assistant.models import Base
from sjtu_learning_assistant.sqlite_recovery import (
    SQLiteRecoveryError,
    _restore_from_backup_locked,
    maintain_sqlite_database,
    sqlite_backup_paths,
    sqlite_migration_guard,
)

SCHEMA_VERSION = "0022"
LEGACY_SQLITE_BASELINE = "0016"
SCHEMA_VERSION_TABLE = "desktop_schema_version"
BUSINESS_TABLES = (
    "courses",
    "emails",
    "email_attachments",
    "sync_runs",
    "sync_state",
    "announcements",
    "assignments",
    "cloud_files",
    "submissions",
    "course_folders",
    "course_files",
    "course_modules",
    "course_module_items",
    "items",
    "notification_events",
    "canonical_courses",
    "timetable_provider_connections",
    "timetable_courses",
    "timetable_sessions",
    "timetable_import_runs",
    "timetable_import_audit",
)
# timetable.py stores and reads naive session times as Asia/Shanghai wall clock.
_SHANGHAI_WALL_CLOCK_COLUMNS: Mapping[str, tuple[str, ...]] = {
    "timetable_sessions": ("start_at", "finish_at"),
}

metadata = MetaData()
schema_version = Table(
    SCHEMA_VERSION_TABLE,
    metadata,
    Column("id", Integer, primary_key=True),
    Column("version", String(32), nullable=False),
    Column("installed_at", DateTime(timezone=True), nullable=False),
    Column("postgres_imported_at", DateTime(timezone=True)),
)


class DesktopDatabaseError(RuntimeError):
    """Raised when SQLite bootstrap or import cannot complete safely."""


class NonEmptyDatabaseError(DesktopDatabaseError):
    """Raised when an import would overwrite existing SQLite business data."""


@dataclass(frozen=True)
class ImportSummary:
    rows_by_table: Mapping[str, int]

    @property
    def total_rows(self) -> int:
        return sum(self.rows_by_table.values())

    def format(self) -> str:
        details = ", ".join(
            f"{table}={self.rows_by_table[table]}" for table in BUSINESS_TABLES
        )
        return f"共导入 {self.total_rows} 行（{details}）"


@dataclass(frozen=True)
class DesktopInitialization:
    schema_version: str
    import_summary: ImportSummary | None = None


def _require_sqlite(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        raise DesktopDatabaseError("桌面数据库操作仅支持 SQLite 目标库。")


def _adopt_legacy_sqlite_schema(engine: Engine) -> str:
    """Normalize a pre-Alembic desktop database to the released 0016 schema."""
    _require_sqlite(engine)
    Base.metadata.create_all(engine)
    metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        # create_all intentionally does not alter existing SQLite tables. Apply the
        # additive desktop migration explicitly and only after inspecting the table.
        email_columns = {
            str(column["name"])
            for column in inspect(connection).get_columns("emails")
        }
        if "body_text" not in email_columns:
            connection.exec_driver_sql("ALTER TABLE emails ADD COLUMN body_text TEXT")
        if "body_html" not in email_columns:
            connection.exec_driver_sql("ALTER TABLE emails ADD COLUMN body_html TEXT")
        if inspect(connection).has_table("ai_chat_sessions"):
            session_columns = {
                str(column["name"])
                for column in inspect(connection).get_columns("ai_chat_sessions")
            }
            if "preset_id" not in session_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE ai_chat_sessions ADD COLUMN "
                    "preset_id VARCHAR(32) NOT NULL DEFAULT 'general'"
                )
        if inspect(connection).has_table("ai_chat_messages"):
            message_columns = {
                str(column["name"])
                for column in inspect(connection).get_columns("ai_chat_messages")
            }
            if "trace_id" not in message_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE ai_chat_messages ADD COLUMN trace_id VARCHAR(36)"
                )
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_ai_chat_messages_trace "
                "ON ai_chat_messages (trace_id)"
            )
        file_columns = {
            str(column["name"])
            for column in inspect(connection).get_columns("course_files")
        }
        ai_columns = {
            "ai_category": "VARCHAR(32)",
            "ai_fingerprint": "VARCHAR(64)",
            "ai_model": "VARCHAR(64)",
            "ai_classified_at": "DATETIME",
        }
        for name, sql_type in ai_columns.items():
            if name not in file_columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE course_files ADD COLUMN {name} {sql_type}"
                )
        manual_columns = (
            ("manual_category", "VARCHAR(32)"),
            ("manual_folder_id", "INTEGER"),
            ("manual_override", "BOOLEAN NOT NULL DEFAULT 0"),
        )
        for name, sql_type in manual_columns:
            if name not in file_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE course_files ADD COLUMN " + name + " " + sql_type
                )
        cloud_columns = (
            ("cloud_path", "TEXT"),
            ("cloud_size", "BIGINT"),
            ("cloud_backed_up_at", "DATETIME"),
        )
        inspector = inspect(connection)
        for table_name in ("course_files", "email_attachments"):
            if not inspector.has_table(table_name):
                continue
            existing_columns = {
                str(column["name"])
                for column in inspector.get_columns(table_name)
            }
            for name, sql_type in cloud_columns:
                if name not in existing_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE " + table_name + " ADD COLUMN " + name + " " + sql_type
                    )
        existing = connection.scalar(select(schema_version.c.id).where(schema_version.c.id == 1))
        if existing is None:
            connection.execute(
                insert(schema_version).values(
                    id=1,
                    version=LEGACY_SQLITE_BASELINE,
                    installed_at=now,
                    postgres_imported_at=None,
                )
            )
        else:
            connection.execute(
                update(schema_version)
                .where(schema_version.c.id == 1)
                .values(version=LEGACY_SQLITE_BASELINE)
            )
    _widen_legacy_download_constraint(engine)
    return LEGACY_SQLITE_BASELINE


def _widen_legacy_download_constraint(engine: Engine) -> None:
    """Add 'cloud_only' to the legacy CHECK without cascading child deletes."""
    with engine.connect() as connection:
        download_constraints = {
            str(constraint.get("name")): str(constraint.get("sqltext") or "")
            for constraint in inspect(connection).get_check_constraints("course_files")
        }
        old_download_constraint = download_constraints.get(
            "ck_course_files_download_status"
        )
        if old_download_constraint is None or "cloud_only" in old_download_constraint:
            return
        # Batch mode drops and recreates course_files. With foreign_keys=ON SQLite
        # turns that DROP into an implicit DELETE that cascades to items and
        # course_module_items, so the rebuild must run with enforcement disabled.
        connection.rollback()
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        try:
            if connection.exec_driver_sql("PRAGMA foreign_keys").scalar():
                raise DesktopDatabaseError("无法安全重建 course_files 约束，已停止升级。")
            operations = Operations(MigrationContext.configure(connection))
            with operations.batch_alter_table("course_files") as batch:
                batch.drop_constraint(
                    "ck_course_files_download_status", type_="check"
                )
                batch.create_check_constraint(
                    "ck_course_files_download_status",
                    "download_status IN ('pending', 'downloaded', 'failed', 'cloud_only')",
                )
            connection.commit()
        finally:
            connection.rollback()
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.commit()


def _migration_root() -> Path:
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        return Path(frozen_root) / "migrations"
    return Path(__file__).resolve().parent.parent / "migrations"


def _alembic_config(engine: Engine) -> Config:
    config = Config()
    config.set_main_option(
        "script_location", str(_migration_root()).replace("%", "%%")
    )
    config.set_main_option("sqlalchemy.url", str(engine.url).replace("%", "%%"))
    return config


def _known_sqlite_revisions(engine: Engine) -> set[str]:
    script = ScriptDirectory.from_config(_alembic_config(engine))
    revisions = {
        item.revision
        for item in script.iterate_revisions(SCHEMA_VERSION, LEGACY_SQLITE_BASELINE)
    }
    revisions.add(LEGACY_SQLITE_BASELINE)
    return revisions


def _current_alembic_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def _run_alembic(engine: Engine, operation: Callable[[Config], None]) -> None:
    config = _alembic_config(engine)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        operation(config)


def _write_schema_marker(engine: Engine, version: str) -> None:
    metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        existing = connection.scalar(
            select(schema_version.c.id).where(schema_version.c.id == 1)
        )
        if existing is None:
            connection.execute(
                insert(schema_version).values(
                    id=1,
                    version=version,
                    installed_at=now,
                    postgres_imported_at=None,
                )
            )
        else:
            connection.execute(
                update(schema_version)
                .where(schema_version.c.id == 1)
                .values(version=version)
            )


def _upgrade_sqlite_with_alembic(engine: Engine) -> str:
    revision = _current_alembic_revision(engine)
    if revision is None:
        inspector = inspect(engine)
        is_fresh_database = not any(
            inspector.has_table(table_name) for table_name in BUSINESS_TABLES
        )
        _adopt_legacy_sqlite_schema(engine)
        baseline = SCHEMA_VERSION if is_fresh_database else LEGACY_SQLITE_BASELINE
        _run_alembic(
            engine,
            lambda config: command.stamp(config, baseline),
        )
    elif revision not in _known_sqlite_revisions(engine):
        raise DesktopDatabaseError(
            f"无法识别 SQLite Alembic 版本 {revision}，已停止自动升级。"
        )

    _run_alembic(engine, lambda config: command.upgrade(config, "head"))
    revision = _current_alembic_revision(engine)
    if revision != SCHEMA_VERSION:
        raise DesktopDatabaseError("SQLite Alembic 迁移未到达预期版本。")
    _write_schema_marker(engine, revision)
    return revision


def bootstrap_sqlite(engine: Engine) -> str:
    """Upgrade SQLite through the single Alembic migration path."""
    _require_sqlite(engine)
    database_path = sqlite_database_path(str(engine.url))
    snapshot_created = False
    restore_outcome: bool | BaseException | None = None
    try:
        if database_path is None:
            return _upgrade_sqlite_with_alembic(engine)
        with sqlite_migration_guard(database_path) as create_backup:
            current_revision = _current_alembic_revision(engine)
            if (
                current_revision is not None
                and current_revision not in _known_sqlite_revisions(engine)
            ):
                raise DesktopDatabaseError(
                    f"无法识别 SQLite Alembic 版本 {current_revision}，已停止自动升级。"
                )
            if current_revision != SCHEMA_VERSION:
                snapshot_created = create_backup()
            try:
                return _upgrade_sqlite_with_alembic(engine)
            except Exception:
                if snapshot_created:
                    # Restore before releasing the lock: once released, another
                    # process may snapshot this half-migrated file as backup-1
                    # and a later "restore latest" would bring that back.
                    engine.dispose()
                    try:
                        restore_outcome = _restore_from_backup_locked(
                            database_path, sqlite_backup_paths(database_path)[0]
                        )
                    except (OSError, SQLiteRecoveryError) as restore_error:
                        restore_outcome = restore_error
                raise
    except Exception as exc:
        engine.dispose()
        if snapshot_created and database_path is not None:
            if isinstance(restore_outcome, BaseException):
                raise DesktopDatabaseError(
                    "本地数据库升级失败，且未能自动恢复迁移前快照；"
                    "请关闭其他学习助手进程后重启应用。"
                ) from restore_outcome
            if restore_outcome is True:
                raise DesktopDatabaseError(
                    "本地数据库升级失败，已自动恢复迁移前快照；请更新应用后重试。"
                ) from exc
        if isinstance(exc, DesktopDatabaseError):
            raise
        if isinstance(exc, SQLiteRecoveryError):
            raise DesktopDatabaseError(str(exc)) from exc
        if isinstance(exc, OSError):
            raise DesktopDatabaseError(
                "本地数据库正被其他进程使用或无法访问，请稍后重试。"
            ) from exc
        raise DesktopDatabaseError("本地数据库升级失败，请更新应用后重试。") from exc


def get_schema_version(engine: Engine) -> str | None:
    """Return the authoritative Alembic revision, with a legacy marker fallback."""
    _require_sqlite(engine)
    revision = _current_alembic_revision(engine)
    if revision is not None:
        return revision
    if not inspect(engine).has_table(SCHEMA_VERSION_TABLE):
        return None
    with engine.connect() as connection:
        return connection.scalar(
            select(schema_version.c.version).where(schema_version.c.id == 1)
        )


def _business_row_counts(connection: Connection) -> dict[str, int]:
    return {
        table_name: int(
            connection.scalar(select(func.count()).select_from(Base.metadata.tables[table_name]))
            or 0
        )
        for table_name in BUSINESS_TABLES
    }


def _copy_table(
    source: Connection,
    target: Connection,
    table_name: str,
) -> tuple[int, list[tuple[int, int | None]]]:
    table = Base.metadata.tables[table_name]
    rows = [dict(row) for row in source.execute(select(table)).mappings()]
    datetime_columns = tuple(
        column.name for column in table.columns if isinstance(column.type, DateTime)
    )
    local_wall_clock_columns = _SHANGHAI_WALL_CLOCK_COLUMNS.get(table_name, ())
    for row in rows:
        for column_name in datetime_columns:
            value = row.get(column_name)
            if isinstance(value, datetime) and value.tzinfo is not None:
                # SQLite stores DateTime values without an offset. Normalize to UTC so
                # callers that interpret naive database timestamps as UTC keep the instant.
                # Timetable session times are read back as Asia/Shanghai wall clock.
                target_zone = (
                    ZoneInfo("Asia/Shanghai")
                    if column_name in local_wall_clock_columns
                    else timezone.utc
                )
                row.__setitem__(
                    column_name, value.astimezone(target_zone).replace(tzinfo=None)
                )
    parent_links: list[tuple[int, int | None]] = []
    if table_name == "course_folders":
        for row in rows:
            parent_links.append((int(row["id"]), row.get("parent_folder_id")))
            row["parent_folder_id"] = None
    if rows:
        target.execute(insert(table), rows)
    return len(rows), parent_links


def _postgres_import_marker(connection: Connection) -> datetime | None:
    return connection.scalar(
        select(schema_version.c.postgres_imported_at).where(schema_version.c.id == 1)
    )


def import_postgres_data(
    sqlite_engine: Engine,
    *,
    postgres_url: str | None = None,
    source_engine: Engine | None = None,
    copy_table: Callable[
        [Connection, Connection, str], tuple[int, list[tuple[int, int | None]]]
    ] = _copy_table,
) -> ImportSummary:
    """Copy every business table atomically, preserving values and identifiers."""
    _require_sqlite(sqlite_engine)
    bootstrap_sqlite(sqlite_engine)
    owns_source = source_engine is None
    if source_engine is None:
        source_engine = create_database_engine(
            postgres_url or get_postgres_database_url(required=True)
        )
    if source_engine.dialect.name != "postgresql" and owns_source:
        source_engine.dispose()
        raise DesktopDatabaseError("导入源必须是 PostgreSQL。")

    try:
        with source_engine.connect() as source, sqlite_engine.begin() as target:
            # sqlite3 默认在首次写入时才真正开始事务；先锁定写入，确保
            # 空库/已导入判定与后续复制共享事务，避免并发导入同时通过判定。
            target.exec_driver_sql("BEGIN IMMEDIATE")
            counts = _business_row_counts(target)
            nonempty = {name: count for name, count in counts.items() if count}
            if nonempty:
                detail = ", ".join(f"{name}={count}" for name, count in nonempty.items())
                raise NonEmptyDatabaseError(
                    f"SQLite 业务库非空，已拒绝导入（{detail}）。"
                )
            if _postgres_import_marker(target) is not None:
                raise DesktopDatabaseError("该 SQLite 库已经完成过 PostgreSQL 导入。")

            imported: dict[str, int] = {}
            folder_links: list[tuple[int, int | None]] = []
            for table_name in BUSINESS_TABLES:
                count, links = copy_table(source, target, table_name)
                imported[table_name] = count
                folder_links.extend(links)
                if table_name == "course_folders" and folder_links:
                    folders = Base.metadata.tables["course_folders"]
                    for folder_id, parent_id in folder_links:
                        if parent_id is not None:
                            target.execute(
                                update(folders)
                                .where(folders.c.id == folder_id)
                                .values(parent_folder_id=parent_id)
                            )

            target.execute(
                update(schema_version)
                .where(schema_version.c.id == 1)
                .values(postgres_imported_at=datetime.now(timezone.utc))
            )
        return ImportSummary(imported)
    finally:
        if owns_source:
            source_engine.dispose()


def initialize_desktop_database(
    engine: Engine,
    *,
    skip_import: bool = False,
    postgres_url: str | None = None,
) -> DesktopInitialization:
    """Bootstrap SQLite and, when available, perform its one-time safe import."""
    _require_sqlite(engine)
    database_path = sqlite_database_path(str(engine.url))
    version = bootstrap_sqlite(engine)
    if database_path is not None:
        try:
            maintain_sqlite_database(database_path)
        except SQLiteRecoveryError as exc:
            raise DesktopDatabaseError(str(exc)) from exc
        except OSError as exc:
            raise DesktopDatabaseError(
                "无法创建本地数据库例行快照，请检查磁盘空间和目录权限。"
            ) from exc
    if skip_import:
        return DesktopInitialization(schema_version=version)

    with engine.connect() as connection:
        if _postgres_import_marker(connection) is not None:
            return DesktopInitialization(schema_version=version)
        if any(_business_row_counts(connection).values()):
            return DesktopInitialization(schema_version=version)

    source_url = postgres_url
    # An explicit SQLite URL is commonly used by tests and previews. It must fully
    # override the Keychain-backed legacy database unless import-postgres is invoked.
    if source_url is None and os.environ.get(DATABASE_URL_ENV):
        return DesktopInitialization(schema_version=version)
    if source_url is None:
        try:
            source_url = get_postgres_database_url(required=False)
        except DatabaseConfigError as exc:
            raise DesktopDatabaseError("无法读取 PostgreSQL 导入配置。") from exc
    if not source_url:
        return DesktopInitialization(schema_version=version)
    summary = import_postgres_data(engine, postgres_url=source_url)
    return DesktopInitialization(schema_version=version, import_summary=summary)
