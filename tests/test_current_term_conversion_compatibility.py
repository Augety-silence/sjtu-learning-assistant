"""旧格式失败的确定性续转及不支持格式的只读保留。"""
import hashlib
import json
import time
import uuid
from unittest.mock import Mock

import pytest
from sqlalchemy.orm import Session

from sjtu_learning_assistant.current_term_markdown import (
    CONVERSION_REVISION, SOURCE, file_fingerprint, ready_records, version_of,
)
from sjtu_learning_assistant.current_term_md_conversion import convert_local
from sjtu_learning_assistant.document_text import DocumentTextError
from sjtu_learning_assistant.models import CourseFile, SyncState
from test_current_term_local_foundation import local_setup, stored_job


def failed_temporary(local_setup, suffix, error_type, payload=b'old local source'):
    engine, root, _, downloader, make, _ = local_setup
    with Session(engine) as session, session.begin():
        file = session.get(CourseFile, 1)
        file.display_name = '旧资料' + suffix
        file.local_path = None
        file.download_status = 'pending'
        file.size = len(payload)
        session.flush()
        version = version_of(file)
        key = hashlib.sha256((str(root)+'\0'+file.source_id+'\0'+version).encode()).hexdigest()
        source_id = file.source_id
    token = uuid.uuid4().hex
    cache = root / f'Knowledge Markdown/Current Term/.cache/{key}/{token}'
    cache.mkdir(parents=True)
    source = cache / 'source.bin'
    source.write_bytes(payload)
    (cache / 'owner.json').write_text(json.dumps(dict(key=key, token=token)), encoding='utf-8')
    fingerprint = file_fingerprint(source)
    (cache / 'download.json').write_text(json.dumps(dict(source_id=source_id,
        size=len(payload), sha256=fingerprint['sha256'])), encoding='utf-8')
    job = dict(schema=1, root=str(root), key=key, version=version, source_id=source_id,
        name='旧资料'+suffix, originally_downloaded=False, state='failed', attempts=3,
        error_type=error_type, error='旧转换器不支持，原件保留。', retry_after=time.time()+86400,
        cache=cache.relative_to(root).as_posix(), token=token,
        temporary_path=source.relative_to(root).as_posix(), temporary_fingerprint=fingerprint,
        download_attempts=1, retained_unknown_result={'unchanged': True})
    with Session(engine) as session, session.begin():
        session.add(SyncState(source=SOURCE, resource=key, cursor=json.dumps(job), status='idle'))
    return engine, root, downloader, make, source, job


def test_new_unsupported_source_is_recorded_without_download_or_false_completion(local_setup):
    engine, root, _, downloader, make, _ = local_setup
    with Session(engine) as session, session.begin():
        file = session.get(CourseFile, 1)
        file.display_name = 'code.zip'
        file.download_status = 'pending'
    result = make().run_once()
    assert result['unsupported'] == 1 and result['failed'] == result['pending'] == result['completed'] == 0
    job = stored_job(engine)
    assert job['state'] == 'unsupported' and job['attempts'] == 0
    assert '不支持' in job['unsupported_reason'] and result['issues']
    assert not job.get('temporary_path') and not (root / 'Knowledge Markdown').exists()
    assert make().run_once()['unsupported'] == 1
    downloader.assert_not_called()
    assert ready_records(engine, root) == []


def test_existing_unsupported_failed_cache_and_counters_are_preserved(local_setup):
    engine, root, downloader, make, source, before = failed_temporary(local_setup, '.zip', 'DocumentTextError')
    source_hash = file_fingerprint(source)
    result = make().run_once()
    assert result['unsupported'] == 1 and result['failed'] == result['completed'] == result['pending'] == 0
    after = stored_job(engine)
    assert after['state'] == 'unsupported' and after['unsupported_reason']
    for key, value in before.items():
        if key != 'state':
            assert after[key] == value
    assert file_fingerprint(source) == source_hash
    assert make().run_once()['unsupported'] == 1
    downloader.assert_not_called()
    assert ready_records(engine, root) == []


@pytest.mark.parametrize('suffix,error_type', (('.html', 'DocumentTextError'),
    ('.htm', 'DocumentTextError'), ('.ipynb', 'ValueError')))
def test_newly_supported_old_failure_resumes_once_from_verified_local_source(local_setup, suffix, error_type):
    engine, root, downloader, make, _, before = failed_temporary(local_setup, suffix, error_type,
        b'<html>old verified course content</html>' if suffix != '.ipynb' else b'{"cells": [], "nbformat": 4}')
    converter = Mock(wraps=convert_local)
    result = make(converter).run_once()
    assert result['completed'] == 1 and result['failed'] == result['unsupported'] == 0
    after = stored_job(engine)
    assert after['conversion_revision'] == CONVERSION_REVISION and after['attempts'] == 4
    assert after['download_attempts'] == before['download_attempts']
    assert after['retained_unknown_result'] == before['retained_unknown_result']
    assert after['temporary_fingerprint'] == before['temporary_fingerprint']
    assert len(ready_records(engine, root)) == 1
    assert make(converter).run_once()['completed'] == 1
    converter.assert_called_once()
    downloader.assert_not_called()


def test_revision_failure_does_not_trigger_second_conversion_or_download(local_setup):
    engine, root, downloader, make, source, _ = failed_temporary(local_setup, '.ipynb', 'ValueError')
    converter = Mock(side_effect=DocumentTextError('此原件仍无法完整转换'))
    assert make(converter).run_once()['failed'] == 1
    after = stored_job(engine)
    assert after['conversion_revision'] == CONVERSION_REVISION and after['attempts'] == 4
    assert source.read_bytes() == b'old local source'
    assert make(converter).run_once()['failed'] == 1
    converter.assert_called_once()
    downloader.assert_not_called()
    assert ready_records(engine, root) == []


@pytest.mark.parametrize('suffix,error_type', (('.txt', 'ValueError'), ('.html', 'ValueError'),
    ('.ipynb', 'OSError'), ('.pdf', 'DocumentTextError')))
def test_other_failed_types_and_formats_are_not_generically_retried(local_setup, suffix, error_type):
    engine, root, downloader, make, source, _ = failed_temporary(local_setup, suffix, error_type)
    converter = Mock(side_effect=AssertionError('不能泛化恢复旧失败'))
    assert make(converter).run_once()['failed'] == 1
    assert stored_job(engine)['attempts'] == 3 and not stored_job(engine).get('conversion_revision')
    assert source.read_bytes() == b'old local source'
    converter.assert_not_called()
    downloader.assert_not_called()
    assert ready_records(engine, root) == []


@pytest.mark.parametrize('change', ('source', 'missing', 'markdown'))
def test_unverified_original_and_recorded_manual_markdown_prevent_legacy_resume(local_setup, change):
    engine, root, downloader, make, source, job = failed_temporary(local_setup, '.ipynb', 'ValueError')
    if change == 'source':
        source.write_bytes(b'changed user original')
    elif change == 'missing':
        source.unlink()
    else:
        markdown = root / 'Knowledge Markdown/Current Term/Documents/manual.md'
        markdown.parent.mkdir(parents=True)
        markdown.write_text('人工知识稿不得覆盖', encoding='utf-8')
        job['md_path'] = markdown.relative_to(root).as_posix()
        with Session(engine) as session, session.begin():
            state = session.get(SyncState, session.query(SyncState.id).filter_by(resource=job['key']).scalar())
            state.cursor = json.dumps(job)
    converter = Mock(side_effect=AssertionError('拒绝变更或已有知识稿'))
    assert make(converter).run_once()['failed'] == 1
    assert stored_job(engine)['attempts'] == 3 and not stored_job(engine).get('conversion_revision')
    converter.assert_not_called()
    downloader.assert_not_called()
    if change == 'source':
        assert source.read_bytes() == b'changed user original'
    elif change == 'markdown':
        assert markdown.read_text(encoding='utf-8') == '人工知识稿不得覆盖'


def test_failed_notebook_uses_identical_downloaded_copy_without_deleting_cache(local_setup):
    payload = b'{"cells": [], "nbformat": 4}'
    engine, root, downloader, make, old, before = failed_temporary(local_setup, '.ipynb', 'ValueError', payload)
    original = root / before["name"]
    original.write_bytes(payload)
    with Session(engine) as session, session.begin():
        file = session.get(CourseFile, 1)
        file.local_path = str(original)
        file.download_status = "downloaded"
    result = make().run_once()
    assert result["completed"] == 1 and result["failed"] == 0
    assert stored_job(engine)["originally_downloaded"] is True
    assert len(ready_records(engine, root)) == 1
    assert original.read_bytes() == old.read_bytes() == payload
    downloader.assert_not_called()
