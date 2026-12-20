"""首次知识目录初始化仅接受登记完整产物，不清理未知残留。"""
import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.current_term_markdown import (
    CurrentTermMarkdown, SOURCE, file_fingerprint, validate_current_term_bootstrap,
)
from sjtu_learning_assistant.current_term_md_conversion import convert_local
from sjtu_learning_assistant.models import CourseFile, SyncState
from test_current_term_local_foundation import local_setup, stored_job


def prepare_local(local_setup, *, asset=False):
    engine, root, _, _, make, register = local_setup
    path = root / '资料.txt'
    path.write_text('可进入知识目录的完整资料', encoding='utf-8')
    register(path)
    def convert(*args):
        result = convert_local(*args)
        if asset:
            target = Path(args[2]) / 'assets' / 'image.png'
            target.parent.mkdir()
            target.write_bytes(b'registered image')
            result['assets']['assets/image.png'] = file_fingerprint(target)
        return result
    assert make(convert).run_once()['completed'] == 1
    return engine, root, stored_job(engine)


def test_registered_local_md_assets_and_lock_are_valid_bootstrap(local_setup):
    engine, root, job = prepare_local(local_setup, asset=True)
    lock = root / 'Knowledge Markdown/99_System/Document-Compiler.lock'
    lock.parent.mkdir()
    lock.write_bytes(b'0')
    before = {path: path.read_bytes() for path in (root / job['md_path'], lock)}
    assert validate_current_term_bootstrap(engine, root)
    assert before == {path: path.read_bytes() for path in before}


@pytest.mark.parametrize('change', ('asset', 'lock', 'empty_directory', 'unfinished', 'missing_md'))
def test_changed_or_unfinished_outputs_block_without_cleanup(local_setup, change):
    engine, root, job = prepare_local(local_setup, asset=True)
    if change == 'asset':
        path = root / next(iter(job['assets']))
        path.write_bytes(b'changed image')
    elif change == 'lock':
        path = root / 'Knowledge Markdown/99_System/Document-Compiler.lock'
        path.parent.mkdir()
        path.write_bytes(b'unknown lock contents')
    elif change == 'empty_directory':
        path = root / 'Knowledge Markdown/Current Term/Documents/unregistered'
        path.mkdir()
    elif change == 'unfinished':
        path = root / job['md_path']
        with Session(engine) as session, session.begin():
            state = session.scalar(select(SyncState).where(SyncState.resource == job['key']))
            job['state'] = 'md_ready'
            state.cursor = json.dumps(job)
    else:
        path = root / job['md_path']
        path.unlink()
    before = path.read_bytes() if path.is_file() else None
    assert not validate_current_term_bootstrap(engine, root)
    if before is not None:
        assert path.read_bytes() == before
    if change == 'empty_directory':
        assert path.is_dir()


def prepare_temporary(local_setup):
    engine, root, settings, _, _, _ = local_setup
    payload = '临时下载的完整正文'.encode('utf-8')
    with Session(engine) as session, session.begin():
        file = session.get(CourseFile, 1)
        file.download_status = 'pending'
        file.local_path = None
        file.size = len(payload)
    def download(source_id, directory, size, cancelled):
        path = directory / 'source.bin'
        path.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        (directory / 'download.json').write_text(json.dumps(dict(
            source_id=source_id, size=len(payload), sha256=digest)), encoding='utf-8')
        return path, len(payload), digest
    worker = CurrentTermMarkdown(engine, lambda: settings, download)
    assert worker.run_once()['completed'] == 1
    return engine, root, stored_job(engine), payload


@pytest.mark.parametrize('change', ('none', 'owner', 'receipt', 'source', 'residual'))
def test_registered_cache_receipts_are_checked_after_original_cleanup(local_setup, change):
    engine, root, job, payload = prepare_temporary(local_setup)
    cache = root / job['cache']
    assert not (cache / 'source.bin').exists()
    if change == 'owner':
        (cache / 'owner.json').write_text(json.dumps(dict(key='foreign', token=job['token'])), encoding='utf-8')
    elif change == 'receipt':
        (cache / 'download.json').write_text(json.dumps(dict(source_id='other', size=len(payload),
            sha256=hashlib.sha256(payload).hexdigest())), encoding='utf-8')
    elif change == 'source':
        (cache / 'source.bin').write_bytes(b'not the registered original')
    elif change == 'residual':
        (cache / '.partial').write_bytes(payload)
    before = {path: path.read_bytes() for path in cache.iterdir() if path.is_file()}
    assert validate_current_term_bootstrap(engine, root) is (change == 'none')
    assert before == {path: path.read_bytes() for path in before}


def test_matching_registered_source_can_remain_without_being_deleted(local_setup):
    engine, root, job, payload = prepare_temporary(local_setup)
    original = root / job['temporary_path']
    original.write_bytes(payload)
    assert validate_current_term_bootstrap(engine, root)
    assert original.read_bytes() == payload
