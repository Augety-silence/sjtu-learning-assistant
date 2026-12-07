import json
from pathlib import Path
import sqlite3

import pytest

from sjtu_learning_assistant.version_profiles import prepare_profile, VersionProfileError


def seed(root):
    (root / 'data').mkdir()
    with sqlite3.connect(root / 'data/app.db') as db:
        db.executescript("CREATE TABLE desktop_schema_version(id INTEGER, version TEXT); INSERT INTO desktop_schema_version VALUES(1,'0016'); CREATE TABLE notes(value TEXT); INSERT INTO notes VALUES('old-data');")
    (root / 'settings.json').write_text(json.dumps(dict(ai_reply_language='en', future_setting=True)))


def prepare(root, version, revisions=('0016',)):
    return prepare_profile(root, version, supported_revisions=set(revisions),
                           settings_projector=lambda data: dict(ai_reply_language=data.get('ai_reply_language', 'auto')))


def test_round_trip_preserves_each_line_and_original_database(tmp_path):
    seed(tmp_path)
    original = (tmp_path / 'data/app.db').read_bytes()
    one = prepare(tmp_path, '1.0.0')['profile']
    with sqlite3.connect(one / 'data/app.db') as db:
        db.execute("INSERT INTO notes VALUES('first-version-change')")
    two = prepare(tmp_path, '2.0.0', ('0016', '0022'))['profile']
    with sqlite3.connect(two / 'data/app.db') as db:
        assert db.execute('SELECT COUNT(*) FROM notes').fetchone()[0] == 2
        db.execute("INSERT INTO notes VALUES('new-version-only')")
        db.execute("CREATE TABLE alembic_version(version_num TEXT)")
        db.execute("INSERT INTO alembic_version VALUES('0022')")
    assert not prepare(tmp_path, '1.0.0')['created']
    with sqlite3.connect(one / 'data/app.db') as db:
        assert db.execute('SELECT COUNT(*) FROM notes').fetchone()[0] == 2
    assert not prepare(tmp_path, '2.0.1', ('0016', '0022'))['created']
    with sqlite3.connect(two / 'data/app.db') as db:
        assert db.execute('SELECT COUNT(*) FROM notes').fetchone()[0] == 3
    assert (tmp_path / 'data/app.db').read_bytes() == original
    assert 'future_setting' not in json.loads((one / 'settings.json').read_text())


def test_new_old_line_does_not_open_a_newer_database(tmp_path):
    seed(tmp_path)
    two = prepare(tmp_path, '2.0.0')['profile']
    with sqlite3.connect(two / 'data/app.db') as db:
        db.execute("CREATE TABLE alembic_version(version_num TEXT)")
        db.execute("INSERT INTO alembic_version VALUES('0022')")
    one = prepare(tmp_path, '1.1.0')
    assert one['database_seed'] == 'compatible_snapshot'
    with sqlite3.connect(one['profile'] / 'data/app.db') as db:
        assert db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='alembic_version'").fetchone()[0] == 0


def test_symlink_profile_is_not_followed(tmp_path):
    (tmp_path / 'version-profiles').mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    (tmp_path / 'version-profiles/1.0').symlink_to(outside, target_is_directory=True)
    with pytest.raises(VersionProfileError):
        prepare(tmp_path, '1.0.0')
    assert not any(outside.iterdir())


@pytest.mark.parametrize('version', ['../1.0', '1.0', '1.0.0/other', '2.0.0-rc.1'])
def test_invalid_version_is_rejected(tmp_path, version):
    with pytest.raises(VersionProfileError):
        prepare(tmp_path, version)


def test_corrupt_source_is_preserved_and_never_promoted(tmp_path):
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data/app.db').write_bytes(b'corrupt')
    with pytest.raises(VersionProfileError):
        prepare(tmp_path, '2.0.0')
    assert (tmp_path / 'data/app.db').read_bytes() == b'corrupt'
    assert not (tmp_path / 'version-profiles/2.0').exists()


def test_sqlite_backup_includes_committed_wal(tmp_path):
    seed(tmp_path)
    with sqlite3.connect(tmp_path / 'data/app.db') as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute("INSERT INTO notes VALUES('committed-wal')")
        db.commit()
        result = prepare(tmp_path, '2.0.0')
        with sqlite3.connect(result['profile'] / 'data/app.db') as copied:
            assert copied.execute('SELECT COUNT(*) FROM notes').fetchone()[0] == 2


def test_backup_and_revision_connections_are_closed(tmp_path, monkeypatch):
    from sjtu_learning_assistant import version_profiles
    source = tmp_path / 'source.db'
    target = tmp_path / 'copied.db'
    with sqlite3.connect(source) as db:
        db.execute('CREATE TABLE desktop_schema_version(id INTEGER, version TEXT)')
        db.execute("INSERT INTO desktop_schema_version VALUES(1, '0016')")
    db.close()
    real_connect = sqlite3.connect
    opened = []
    def track_connection(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        opened.append(connection)
        return connection
    monkeypatch.setattr(version_profiles.sqlite3, 'connect', track_connection)
    version_profiles.copy_database(source, target)
    assert version_profiles.database_revision(target) == '0016'
    assert len(opened) == 3
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match='closed'):
            connection.execute('SELECT 1')
    moved = tmp_path / 'moved.db'
    target.rename(moved)
    assert moved.is_file()


def test_version_settings_snapshot_is_utf8_with_non_utf8_default_locale(tmp_path, monkeypatch):
    from sjtu_learning_assistant import version_profiles
    import os
    real_fdopen = os.fdopen
    def non_utf8_default(fd, mode='r', *args, **kwargs):
        if 'b' not in mode and 'encoding' not in kwargs:
            kwargs['encoding'] = 'cp1252'
        return real_fdopen(fd, mode, *args, **kwargs)
    monkeypatch.setattr(version_profiles.os, 'fdopen', non_utf8_default)
    value = '合成配置 — 中文与 emoji 📚'
    source = tmp_path / 'settings.json'
    source.write_text(json.dumps({'archive_root': value}, ensure_ascii=False), encoding='utf-8')
    original = source.read_bytes()
    result = version_profiles.prepare_profile(
        tmp_path, '2.1.4', supported_revisions=set(), settings_projector=dict)
    snapshot = result['profile'] / 'settings.json'
    assert json.loads(snapshot.read_text(encoding='utf-8'))['archive_root'] == value
    assert source.read_bytes() == original
    assert not version_profiles.prepare_profile(
        tmp_path, '2.1.4', supported_revisions=set(), settings_projector=dict)['created']


def test_linked_ancestor_does_not_create_profiles_outside_root(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    linked = tmp_path / 'linked-parent'
    linked.symlink_to(outside, target_is_directory=True)
    with pytest.raises(VersionProfileError):
        prepare(linked / 'app-root', '2.1.4')
    assert not (outside / 'app-root').exists()


def test_bootstrap_rejects_linked_ancestor_before_modifying_keyring_or_environment(tmp_path, monkeypatch):
    from sjtu_learning_assistant.version_bridge import bootstrap
    from sjtu_learning_assistant.local_credential_store import LocalCredentialError
    import keyring
    import os
    outside = tmp_path / 'outside'
    outside.mkdir()
    linked = tmp_path / 'linked-parent'
    linked.symlink_to(outside, target_is_directory=True)
    calls = []
    monkeypatch.setattr(keyring, 'set_keyring', lambda *args: calls.append(args))
    before = dict(os.environ)
    with pytest.raises((LocalCredentialError, VersionProfileError)):
        bootstrap('2.1.4', linked / 'app-root', migrate_legacy=False)
    assert calls == []
    assert dict(os.environ) == before
    assert not (outside / 'app-root').exists()
