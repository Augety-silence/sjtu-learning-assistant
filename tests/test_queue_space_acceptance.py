"""Batch 1 queue acceptance. Synthetic bytes, a temporary archive and SQLite only."""
from collections import Counter
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import sqlite3

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from sjtu_learning_assistant import current_term_markdown as queue, streaming_storage as space
from sjtu_learning_assistant.local_settings import LocalSettings
from sjtu_learning_assistant.models import Base, Course, CourseFile, SyncState


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    engine = create_engine(URL.create('sqlite+pysqlite', database=str(tmp_path / 'test.sqlite')))
    Base.metadata.create_all(engine)
    root = tmp_path / 'archive'; root.mkdir()
    calls, payloads = [], {}
    stamp = datetime(2026, 1, 12, tzinfo=timezone.utc)
    with Session(engine) as db, db.begin():
        db.add(Course(id=1, source_id='course', term_name='2025-2026 Fall', name='Synthetic course', raw_data={}))
    monkeypatch.setattr(space, 'low_power', lambda: False)
    monkeypatch.setattr(queue, 'low_power', lambda: False)
    monkeypatch.setattr(space, 'LIMIT', 24 * 1024)
    monkeypatch.setattr(space, 'free_after_reserve', lambda _: 1 << 25)

    def add(key, size, suffix='.txt', *, local=None):
        raw = (key.encode() * (size // len(key) + 1))[:size]
        payloads[key] = raw
        fields = {}
        if local is not None:
            local.write_bytes(raw)
            fields = dict(local_path=str(local), download_status='downloaded', downloaded_size=size,
                          downloaded_source_updated_at=stamp, download_sha256=hashlib.sha256(raw).hexdigest())
        with Session(engine) as db, db.begin():
            db.add(CourseFile(source_id=key, course_id=1, display_name=key + suffix,
                              size=size, is_active=True, source_updated_at=stamp, last_seen_at=stamp, **fields))

    def download(key, directory, size, cancelled):
        calls.append(key)
        assert size == len(payloads[key]) and not cancelled()
        data = payloads[key]
        digest = hashlib.sha256(data).hexdigest()
        target = directory / 'source.bin'
        target.write_bytes(data)
        (directory / 'download.json').write_text(json.dumps(dict(source_id=key, size=size, sha256=digest)), 'utf-8')
        return target, size, digest

    def make(policy='local'):
        settings = LocalSettings(archive_root=str(root), current_term_md_enabled=True, original_policy=policy)
        return queue.CurrentTermMarkdown(engine, lambda: settings, download)

    def jobs():
        with Session(engine) as db:
            rows = db.scalars(select(SyncState.cursor).where(SyncState.source == queue.SOURCE,
                                                            SyncState.resource != 'scan'))
            values = [json.loads(value) for value in rows]
            return {item['source_id']: item for item in values}
    yield engine, root, add, calls, jobs, make
    engine.dispose()


def test_mixed_sizes_with_foreign_cache_growth_and_release(sandbox, monkeypatch):
    _, root, add, calls, jobs, make = sandbox
    # 4 KiB remains reserved for receipts. Neither file-specific deferral nor
    # foreign cache growth should starve smaller documents or clean foreign data.
    foreign = root / queue.OUTPUT / '.cache' / 'external-activity.bin'
    foreign.parent.mkdir(parents=True)
    foreign.write_bytes(b'e' * (12 * 1024))
    protected = root / 'manual.zip'
    add('manual', 333, '.zip', local=protected)
    before = queue.file_fingerprint(protected)
    for key, size in [('large1', 12 * 1024), ('small1', 384), ('large2', 15 * 1024), ('small2', 512)]:
        add(key, size)
    worker = make()
    summary = worker.run_once()
    assert (summary['status'], summary['total'], summary['existing'], summary['completed'], summary['pending'], summary['failed']) == (
        'blocked', 5, 1, 2, 2, 0)
    assert summary['transfer_failures'] == {'storage_paused': 2}
    assert calls == ['small1', 'small2'] and set(jobs()) == {'small1', 'small2'}
    assert foreign.read_bytes() == b'e' * (12 * 1024) and queue.file_fingerprint(protected) == before

    # The external writer (test, not the queue) fills the entire shared cache.
    foreign.write_bytes(b'g' * (25 * 1024))
    again = worker.run_once()
    assert again['status'] == 'blocked' and again['failed'] == 0 and calls == ['small1', 'small2']
    assert foreign.read_bytes() == b'g' * (25 * 1024) and queue.file_fingerprint(protected) == before
    # Once the external writer frees its own space, exactly the deferred files run.
    foreign.write_bytes(b'e')
    freed = worker.run_once()
    assert freed['completed'] == 4 and freed['pending'] == freed['failed'] == 0
    assert calls == ['small1', 'small2', 'large1', 'large2']
    assert all(item['state'] == 'complete' for item in jobs().values())
    assert foreign.read_bytes() == b'e' and queue.file_fingerprint(protected) == before
    assert worker.run_once()['completed'] == 4 and all(n == 1 for n in Counter(calls).values())


@pytest.mark.parametrize('policy', ['local', 'knowledge'])
def test_conversion_enospc_preserves_published_or_cached_original_and_restart_skips_download(sandbox, monkeypatch, policy):
    _, root, add, calls, jobs, make = sandbox
    protected = root / 'manual.zip'
    add('manual', 200, '.zip', local=protected)
    add('diskfull', 800)
    fingerprint = queue.file_fingerprint(protected)
    real_link = os.link
    failures = []

    def full_at_final_link(src, dest, *args, **kwargs):
        if Path(dest).name == 'document.md':
            failures.append('ENOSPC')
            raise OSError(errno.ENOSPC, 'synthetic disk full at MD publication')
        return real_link(src, dest, *args, **kwargs)

    with monkeypatch.context() as faults:
        faults.setattr(os, 'link', full_at_final_link)
        summary = make(policy).run_once()
    assert failures == ['ENOSPC']
    assert (summary['status'], summary['failed'], summary['pending'], summary['completed']) == ('blocked', 0, 1, 0)
    assert summary['transfer_failures'] == {'storage_paused': 1}
    assert calls == ['diskfull']
    saved = jobs()['diskfull']
    assert saved['state'] == ('original_ready' if policy == 'local' else 'downloaded')
    original = (Path(saved['original_archive']['local_path']) if policy == 'local' else root / saved['temporary_path'])
    before = queue.file_fingerprint(original)
    assert before['sha256'] == saved['temporary_fingerprint']['sha256']
    assert not list((root / queue.OUTPUT / 'Documents').rglob('document.md'))
    assert not queue.ready_records(make(policy).engine, root) and queue.file_fingerprint(protected) == fingerprint
    resumed = make(policy).run_once()
    assert resumed['completed'] == 1 and resumed['pending'] == resumed['failed'] == 0
    assert calls == ['diskfull'] and (root / jobs()['diskfull']['md_path']).is_file()
    if policy == 'local':
        assert queue.file_fingerprint(original) == before
    else:
        # Only the owned temporary copy may be retired, after successful publication.
        assert jobs()['diskfull']['cleaned'] and not original.exists()
    assert queue.file_fingerprint(protected) == fingerprint


def test_full_db_on_inventory_flush_is_a_global_pause_not_failure_or_download(sandbox):
    engine, root, add, calls, jobs, make = sandbox
    protected = root / 'manual.zip'
    add('manual', 150, '.zip', local=protected)
    add('unknown', 128, '.rar')
    before = queue.file_fingerprint(protected)
    attempts = []

    def fail_insert(conn, cursor, sql, *args):
        if sql.startswith('INSERT INTO sync_state'):
            attempts.append(sql.split()[0])
            cause = sqlite3.OperationalError('synthetic db full')
            cause.sqlite_errorcode = sqlite3.SQLITE_FULL
            raise OperationalError(sql, (), cause)

    worker = make('knowledge')
    event.listen(engine, 'before_cursor_execute', fail_insert)
    try:
        result = worker.run_once()
    finally:
        event.remove(engine, 'before_cursor_execute', fail_insert)
    assert attempts == ['INSERT']
    assert result['status'] == 'blocked' and result['failed'] == 0
    assert result['transfer_failures'] == {'storage_paused': 1}
    assert calls == [] and jobs() == {} and queue.file_fingerprint(protected) == before
    recovered = worker.run_once()
    assert recovered['unsupported'] == 1 and recovered['existing'] == 1
    assert jobs()['unknown']['state'] == 'unsupported'
    assert calls == [] and queue.file_fingerprint(protected) == before
