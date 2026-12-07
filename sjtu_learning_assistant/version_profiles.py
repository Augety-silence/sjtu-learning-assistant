"""版本切换的数据快照；不让旧程序写入新版数据库或设置。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing, contextmanager
import tempfile
import uuid

from .local_file_lock import exclusive_file_lock
from .local_credential_store import validated_local_root


class VersionProfileError(RuntimeError):
    def __init__(self):
        super().__init__('版本配置准备未完成；原数据已保留，请检查本机备份。')


def version_line(version):
    match = re.fullmatch(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)', version)
    if match is None:
        raise VersionProfileError()
    return f'{match[1]}.{match[2]}'


def read_json(path):
    if path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024:
        raise VersionProfileError()
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if type(value) is not dict:
        raise VersionProfileError()
    return value


def write_json(path, value):
    fd, name = tempfile.mkstemp(prefix='.version-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        if path.is_symlink():
            raise VersionProfileError()
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def database_revision(path):
    if not path.exists():
        return None
    if path.is_symlink() or path.parent.is_symlink():
        raise VersionProfileError()
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'alembic_version' in tables:
            row = db.execute('SELECT version_num FROM alembic_version').fetchone()
        elif 'desktop_schema_version' in tables:
            row = db.execute('SELECT version FROM desktop_schema_version WHERE id=1').fetchone()
        else:
            return 'unknown' if tables else None
    return row[0] if row and type(row[0]) is str else 'unknown'


def copy_database(source, target):
    if source.is_symlink() or source.parent.is_symlink():
        raise VersionProfileError()
    target.parent.mkdir(mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as origin, closing(sqlite3.connect(target)) as destination:
        origin.backup(destination)
        if destination.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise VersionProfileError()
    if os.name == 'posix':
        target.chmod(0o600)


@contextmanager
def profile_write_lock(root):
    """版本准备和配置导入共用文件锁，防止暴露未写完的配置。"""
    root = validated_local_root(root, VersionProfileError)
    root.mkdir(parents=True, exist_ok=True)
    profiles = root / 'version-profiles'
    if profiles.is_symlink():
        raise VersionProfileError()
    profiles.mkdir(mode=0o700, exist_ok=True)
    lock = profiles / 'profiles.lock'
    if lock.is_symlink():
        raise VersionProfileError()
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with exclusive_file_lock(fd):
            yield profiles
    finally:
        os.close(fd)


def prepare_profile(root, version, *, supported_revisions, settings_projector):
    try:
        root = validated_local_root(root, VersionProfileError)
        line = version_line(version)
        with profile_write_lock(root) as profiles:
            profile = profiles / line
            if profile.exists():
                if profile.is_symlink() or not (profile / 'profile.json').is_file():
                    raise VersionProfileError()
                metadata = read_json(profile / 'profile.json')
                if metadata.get('line') != line or metadata.get('format') != 1:
                    raise VersionProfileError()
                if metadata.get('needs_projection'):
                    incoming = read_json(profile / 'settings.json')
                    write_json(profile / 'settings.json', settings_projector(incoming))
                    metadata.pop('needs_projection')
                    write_json(profile / 'profile.json', metadata)
                result = dict(line=line, created=False, database_seed=metadata.get('database_seed'))
            else:
                state_path = profiles / 'active.json'
                origins = []
                if state_path.exists():
                    previous = read_json(state_path).get('line')
                    if type(previous) is not str or not re.fullmatch(r'\d+\.\d+', previous):
                        raise VersionProfileError()
                    previous_path = profiles / previous
                    if previous_path.is_symlink():
                        raise VersionProfileError()
                    origins.append(previous_path)
                origins.append(root)
                scratch = profiles / ('.prepare-' + uuid.uuid4().hex)
                scratch.mkdir(mode=0o700)
                try:
                    seed = 'empty'
                    for origin in origins:
                        database = origin / 'data/app.db'
                        revision = database_revision(database)
                        if database.exists() and (revision is None or revision in supported_revisions):
                            copy_database(database, scratch / 'data/app.db')
                            seed = 'compatible_snapshot'
                            break
                    for origin in origins:
                        settings = origin / 'settings.json'
                        if settings.exists():
                            write_json(scratch / 'settings.json', settings_projector(read_json(settings)))
                            break
                    metadata = dict(format=1, line=line, version=version, database_seed=seed,
                                    original_profile_preserved=True)
                    write_json(scratch / 'profile.json', metadata)
                    scratch.rename(profile)
                finally:
                    if scratch.exists():
                        import shutil
                        shutil.rmtree(scratch)
                result = dict(line=line, created=True, database_seed=seed)
            write_json(profiles / 'active.json', dict(format=1, line=line, version=version))
            result.update(profile=profile, shared_root=root)
            return result
    except VersionProfileError:
        raise
    except Exception:
        raise VersionProfileError() from None
