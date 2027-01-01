"""Dependency-scoped queue retries and the exact public current_term_md contract."""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant import current_term_markdown as queue
from sjtu_learning_assistant.cloud_storage import CloudAuthError, CloudNotFoundError, CloudNetworkError
from sjtu_learning_assistant.current_term_md_conversion import convert_local
from sjtu_learning_assistant.document_text import DocumentTextError
from sjtu_learning_assistant.models import CourseFile, SyncState
from test_queue_space_acceptance import sandbox  # synthetic temporary DB and download transport


def states(summary):
    return {row['name']: row for row in summary['material_states']}


@contextmanager
def writes(engine):
    counts = Counter()
    def observe(conn, cursor, sql, *args):
        verb = sql.strip().split()[0].upper()
        if verb in {'INSERT', 'UPDATE', 'DELETE'}:
            counts[verb] += 1
    event.listen(engine, 'before_cursor_execute', observe)
    try:
        yield counts
    finally:
        event.remove(engine, 'before_cursor_execute', observe)


@pytest.mark.parametrize('policy', ['knowledge', 'local'])
def test_converter_epoch_changes_only_verified_converter_failure_without_redownload(sandbox, monkeypatch, policy):
    engine, root, add, calls, jobs, make = sandbox
    add('unreadable', 300); add('unknown', 150)
    worker = make(policy)
    repaired = False
    def convert(source, name, destination, cancelled):
        if name == 'unknown.txt':
            raise RuntimeError('private injected exception must not leak')
        if not repaired:
            raise DocumentTextError('private unreadable content')
        return convert_local(source, name, destination, cancelled)
    worker.converter = Mock(side_effect=convert)
    before = worker.run_once(); view = states(before)
    assert view['unreadable.txt']['original_status'] == ('local' if policy == 'local' else 'cached')
    assert (view['unreadable.txt']['failure_code'], view['unreadable.txt']['wake_on']) == (
        'content_unreadable', ['source_version', 'converter_revision'])
    assert view['unknown.txt']['failure_code'] == 'conversion_failed'
    assert before['material_states_total'] == 2 and 'private' not in str(view)
    with Session(engine) as db, db.begin():
        scan = db.scalar(select(SyncState).where(SyncState.source == queue.SOURCE, SyncState.resource == 'scan'))
        old = json.loads(scan.cursor)
        old['scanned_at'] = '2000-01-01T00:00:00+00:00'
        scan.cursor = json.dumps(old)
    with writes(engine) as counts:
        worker.notify(cloud_credentials_changed=True)
        for _ in range(3):
            assert states(worker.run_once()) == view
    assert not counts and worker.converter.call_count == 2
    # New converter, same input fingerprint, no new network call. Unknown errors stay sealed.
    monkeypatch.setattr(queue, 'CONVERSION_REVISION', queue.CONVERSION_REVISION + '-new')
    repaired = True
    after = states(worker.run_once()); resolved = after['unreadable.txt']
    assert (resolved['md_status'], resolved['failure_code'], resolved['wake_on']) == ('ready', None, [])
    assert after['unknown.txt'] == view['unknown.txt']
    with writes(engine) as counts:
        assert states(worker.run_once()) == after
    assert not counts and worker.converter.call_count == 3 and calls == ['unreadable', 'unknown']
    assert (root / jobs()['unreadable']['md_path']).is_file()


def test_changed_cached_original_does_not_allow_converter_wake(sandbox, monkeypatch):
    _, root, add, calls, jobs, make = sandbox
    add('file', 180)
    worker = make('knowledge')
    worker.converter = Mock(side_effect=DocumentTextError('bad content'))
    assert worker.run_once()['failed'] == 1
    path = root / jobs()['file']['temporary_path']; path.write_bytes(b'user-changed')
    monkeypatch.setattr(queue, 'CONVERSION_REVISION', 'synthetic-new')
    result = worker.run_once()
    assert result['failed'] == 1
    view = states(result)['file.txt']
    assert (view['original_status'], view['md_status'], view['wake_on']) == ('unverified', 'unverified', ['manual_review'])
    assert worker.converter.call_count == 1 and calls == ['file'] and path.read_bytes() == b'user-changed'


def test_scope_and_remote_identity_and_credentials_wake_distinct_rows_only(sandbox):
    engine, _, add, calls, _, make = sandbox
    for key in ('auth', 'unavailable'):
        add(key, 128, '.rar')
    stamp = datetime(2025, 10, 10, tzinfo=timezone.utc)
    with Session(engine) as db, db.begin():
        for file in db.scalars(select(CourseFile)):
            file.cloud_path, file.cloud_size, file.cloud_backed_up_at = f'synthetic/{file.source_id}', 128, stamp
    worker = make('local'); contacts = Counter()
    # Put missing first so same-pass auth suppression cannot hide its independent error.
    with Session(engine) as db, db.begin():
        for file in db.scalars(select(CourseFile)):
            if file.source_id == 'auth':
                file.hidden = True
    allow = set()
    def cloud(file, directory, cancelled):
        key = file.source_id; contacts[key] += 1
        if key not in allow:
            raise (CloudAuthError if key == 'auth' else CloudNotFoundError)('opaque local fake')
        return worker.downloader(key, directory, file.cloud_size, cancelled)
    worker.cloud_downloader = cloud
    assert states(worker.run_once())['unavailable.rar']['failure_code'] == 'cloud_not_found'
    with Session(engine) as db, db.begin():
        db.scalar(select(CourseFile).where(CourseFile.source_id == 'auth')).hidden = False
    view = states(worker.run_once())
    assert view['auth.rar']['failure_code'] == 'auth_required'
    with writes(engine) as counts:
        assert states(worker.run_once()) == view
    assert not counts and contacts == {'auth': 1, 'unavailable': 1}
    allow.add('auth'); worker.notify(cloud_credentials_changed=True)
    view = states(worker.run_once())
    assert (view['auth.rar']['original_status'], view['auth.rar']['md_status']) == ('local', 'unsupported')
    assert view['unavailable.rar']['failure_code'] == 'cloud_not_found'
    assert contacts == {'auth': 2, 'unavailable': 1}
    with Session(engine) as db, db.begin():
        missing = db.scalar(select(CourseFile).where(CourseFile.source_id == 'unavailable'))
        missing.cloud_backed_up_at = stamp + timedelta(seconds=1)
    allow.add('unavailable')
    assert states(worker.run_once())['unavailable.rar']['original_status'] == 'local'
    assert contacts == {'auth': 2, 'unavailable': 2}
    assert calls == ['auth', 'unavailable']


def test_source_version_opens_new_material_only_and_ready_md_edits_do_not_wake(sandbox):
    engine, root, add, calls, jobs, make = sandbox
    add('document', 160, '.rar')
    worker = make('knowledge')
    first = states(worker.run_once())['document.rar']
    assert first['md_status'] == 'unsupported' and calls == []
    with Session(engine) as db, db.begin():
        file = db.scalar(select(CourseFile)); file.display_name = 'document.txt'
    second = states(worker.run_once())['document.txt']
    assert second['id'] != first['id'] and second['md_status'] == 'ready' and calls == ['document']
    with Session(engine) as db:
        file = db.scalar(select(CourseFile).where(CourseFile.source_id == 'document'))
        receipts = queue._jobs(db, root)
        assert len(receipts) == 2 and receipts[first['id']]['state'] == 'unsupported'
        item = receipts[second['id']]
        assert item['source_id'] == file.source_id and item['version'] == queue.version_of(file)
        assert item['state'] == 'complete' and 'md_path' not in receipts[first['id']]
    records = queue.ready_records(engine, root)
    assert len(records) == 1 and records[0]['key'] == second['id']
    path = root / item['md_path']; path.write_bytes(b'my existing note')
    view = states(worker.run_once())['document.txt']
    assert view['md_status'] == 'unverified' and view['failure_code'] == 'verification_failed'
    with writes(engine) as counts:
        assert states(worker.run_once())['document.txt'] == view
    assert not counts and calls == ['document'] and path.read_bytes() == b'my existing note'


@pytest.mark.parametrize('policy', ['local', 'knowledge'])
def test_network_failure_budget_not_reopened_by_ordinary_scan_or_credentials(sandbox, monkeypatch, policy):
    engine, _, add, _, _, make = sandbox
    add('network', 128)
    worker = make(policy); attempts = []
    def disconnected(*args):
        attempts.append(True)
        raise CloudNetworkError('synthetic backend outage')
    worker.downloader = disconnected
    # Reuse the module clock API without modifying the rest of the interpreter.
    class VirtualTime:
        now = 1_800_000_000.0
        time_ns = staticmethod(queue.time.time_ns)
        @classmethod
        def time(cls):
            return cls.now
    monkeypatch.setattr(queue, 'time', VirtualTime)
    for n in range(1, 4):
        result = worker.run_once(); view = states(result)['network.txt']
        assert len(attempts) == n and view['failure_code'] == 'network_error'
        assert view['wake_on'] == (['retry_deadline'] if n < 3 else ['manual_review'])
        with writes(engine) as counts:
            worker.notify(cloud_credentials_changed=True)
            assert states(worker.run_once())['network.txt'] == view
        assert not counts and len(attempts) == n
        VirtualTime.now += 4000
    with writes(engine) as counts:
        worker.run_once()
    assert not counts and len(attempts) == 3


def test_bounded_contract_keeps_actionable_row_before_sorted_ok_rows(sandbox):
    _, root, add, calls, _, make = sandbox
    for i in range(52):
        add(f'ok{i}', 45, '.zip', local=root / f'ok{i}.zip')
    add('unsupported', 100, '.rar')
    snapshot = make('knowledge').run_once()
    rows = snapshot['material_states']
    assert snapshot['material_states_total'] == 53 and len(rows) == 50 and calls == []
    assert rows[0]['failure_code'] == 'unsupported_format' and rows[0]['name'] == 'unsupported.rar'
    assert set(rows[0]) == {'id', 'name', 'original_status', 'md_status', 'failure_code', 'wake_on'}
    assert len({r['id'] for r in rows}) == 50 and all(len(r['id']) == 64 for r in rows)


def test_user_edit_of_retained_original_is_not_ready_or_overwritten(sandbox):
    engine, root, add, calls, _, make = sandbox
    add('local', 180)
    worker = make('local'); first = states(worker.run_once())['local.txt']
    assert (first['original_status'], first['md_status']) == ('local', 'ready')
    assert [record['key'] for record in queue.ready_records(engine, root)] == [first['id']]
    with Session(engine) as db:
        receipt = queue._jobs(db, root)[first['id']]
    path = Path(receipt['original_archive']['local_path'])
    path.write_bytes(b'x' * path.stat().st_size)
    view = states(worker.run_once())['local.txt']
    assert (view['original_status'], view['md_status'], view['failure_code']) == ('unverified', 'unverified', 'verification_failed')
    assert queue.ready_records(engine, root) == []
    with writes(engine) as counts:
        assert states(worker.run_once())['local.txt'] == view
    assert not counts and calls == ['local'] and path.read_bytes() == b'x' * 180
