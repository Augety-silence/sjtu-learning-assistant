import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest


spec = importlib.util.spec_from_file_location('mainline_installer', Path(__file__).resolve().parents[1] / 'scripts/install_mainline_macos.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def profile(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    root = tmp_path / 'Library/Application Support/SJTU Learning Assistant/version-profiles'
    source = root / '2.1'
    (source / 'data').mkdir(parents=True)
    (root / 'active.json').write_text(json.dumps({'line': '2.1', 'version': '2.1.2'}))
    (source / 'profile.json').write_text(json.dumps({'format': 1, 'line': '2.1', 'version': '2.1.2'}))
    (source / 'settings.json').write_text('{"ai_reply_language":"zh"}')
    (source / 'external-mcp.json').write_text('{"fixture":{"enabled":true}}')
    with sqlite3.connect(source / 'data/app.db') as db:
        db.executescript("CREATE TABLE desktop_schema_version(id INTEGER,version TEXT); INSERT INTO desktop_schema_version VALUES(1,'0016'); CREATE TABLE notes(value TEXT); INSERT INTO notes VALUES('preserved');")
    return root, source


def test_replacement_seeds_mcp_settings_and_consistent_database(tmp_path, monkeypatch):
    root, source = profile(tmp_path, monkeypatch)
    original = (source / 'profile.json').read_bytes()
    with sqlite3.connect(source / 'data/app.db') as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute("INSERT INTO notes VALUES('committed-wal')")
        db.commit()
        result = installer.seed_profile('2.0.3')
    target = root / '2.0'
    assert result['created'] and result['original_profile_preserved']
    for name in ('settings.json', 'external-mcp.json'):
        assert (target / name).read_bytes() == (source / name).read_bytes()
    assert (source / 'profile.json').read_bytes() == original
    assert json.loads((root / 'active.json').read_text())['line'] == '2.1'
    assert json.loads((target / 'profile.json').read_text())['line'] == '2.0'
    with sqlite3.connect(target / 'data/app.db') as db:
        assert db.execute('SELECT COUNT(*) FROM notes').fetchone()[0] == 2


def test_replacement_never_overwrites_existing_target_profile(tmp_path, monkeypatch):
    root, _ = profile(tmp_path, monkeypatch)
    (root / '2.0').mkdir()
    marker = root / '2.0/original.txt'
    marker.write_text('existing')
    assert not installer.seed_profile('2.0.3')['created']
    assert marker.read_text() == 'existing'


def test_replacement_rejects_links_without_creating_target(tmp_path, monkeypatch):
    root, source = profile(tmp_path, monkeypatch)
    (source / 'linked').symlink_to(tmp_path)
    with pytest.raises(RuntimeError, match='符号链接'):
        installer.seed_profile('2.0.3')
    assert not (root / '2.0').exists()
