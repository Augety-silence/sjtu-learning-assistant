import hashlib
import json
import os
import time
import zipfile

import pytest

from sjtu_learning_assistant.storage_management import maintain_storage, reclaim_recordings


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checkpoint(profile):
    root = profile/'recording-asr/v1'
    source = 'sjtu-video:12:34'
    job_dir = root/'jobs'/sha(source.encode())[:16]
    job_dir.mkdir(parents=True)
    (root/'state.lock').touch()
    kb = profile/'Knowledge Markdown'
    md = kb/'Recordings ASR/test.md'
    md.parent.mkdir(parents=True)
    md.write_bytes(b'full transcript')
    (root/'manifest.json').write_text(json.dumps(dict(authorized_markdown_roots=[str(kb)])))
    (job_dir/'source-video-00.mp4').write_bytes(b'0000ftyp')
    (job_dir/'source-audio.m4a').write_bytes(b'audio')
    (job_dir/'chunk-000.m4a').write_bytes(b'chunk')
    (job_dir/'other.mp4').write_bytes(b'manual')
    (job_dir/'paid.response').write_bytes(b'retained')
    job = dict(source_id=source, state='completed', markdown_root=str(kb), updated_at=time.time()+1,
               markdown_relative='Recordings ASR/test.md', markdown_sha256=sha(md.read_bytes()),
               audio=dict(file='source-audio.m4a', bytes=5, sha256=sha(b'audio')),
               chunks=[dict(file='chunk-000.m4a', bytes=5, sha256=sha(b'chunk'), state='completed')],
               request_count=1)
    (job_dir/'job.json').write_text(json.dumps(job))
    return root, job_dir, job, md


@pytest.mark.parametrize('state', ['school_waiting','publishing','asr_completed','failed','cancelled',
                                   'skipped_source_text','outcome_unknown','user_edit_protected'])
def test_protect_unpublished_paid_jobs(tmp_path, state):
    root, folder, job, md = checkpoint(tmp_path)
    (folder/'job.json').write_text(json.dumps(dict(job, state=state)))
    assert reclaim_recordings(root) == 0
    assert (folder/'source-audio.m4a').exists()


def test_reclaim_verified_only(tmp_path):
    root, folder, job, md = checkpoint(tmp_path)
    assert reclaim_recordings(root, dry_run=True) == 18
    md.write_bytes(b'edited')
    assert reclaim_recordings(root) == 0
    md.write_bytes(b'full transcript')
    (folder/'chunk-000.m4a').write_bytes(b'other')
    assert reclaim_recordings(root) == 13
    assert reclaim_recordings(root) == 0
    for name in ['chunk-000.m4a', 'other.mp4', 'job.json', 'paid.response']:
        assert (folder/name).exists()
    assert md.exists()


def test_verified_skipped_source(tmp_path):
    root, folder, job, md = checkpoint(tmp_path)
    video = tmp_path/'transcripts/v1/videos'/sha(job['source_id'].encode())[:32]
    video.mkdir(parents=True)
    job['chunks'][0].update(state='pending')
    (folder/'job.json').write_text(json.dumps(dict(job, state='skipped_source_text', request_count=0)))
    assert reclaim_recordings(root) == 0
    (video/'raw.vtt').write_bytes(b'subtitles')
    (video/'manifest.json').write_text(json.dumps(dict(source=dict(source_id=job['source_id']),
        raw_sha256=sha(b'subtitles'), artifacts=dict(raw_vtt=dict(path='raw.vtt', sha256=sha(b'subtitles'))))))
    assert reclaim_recordings(root) == 18
    assert (video/'raw.vtt').exists()


def test_only_stale_pages_and_installed_packages(tmp_path):
    slide = tmp_path/'video-slides/v1'/('a'*64)/('b'*64)/'3.image'
    slide.parent.mkdir(parents=True)
    slide.write_bytes(b'image')
    checksum = slide.with_name('3.image.sha256')
    checksum.write_text(sha(b'image'))
    pdf = slide.with_name('slides.pdf')
    pdf.write_bytes(b'pdf')
    for path in [slide, checksum, pdf]:
        os.utime(path, (1, 1))
    update = tmp_path/'updates/job-old'
    update.mkdir(parents=True)
    (update/'install.json').write_text('{"version":"1.0.0"}')
    app = update/'extracted/SJTU Learning Assistant.app'
    app.mkdir(parents=True)
    (app/'bundle').write_bytes(b'abc')
    (app/'user').write_bytes(b'edited')
    with zipfile.ZipFile(update/'release.zip','w') as z:
        z.writestr('SJTU Learning Assistant.app/bundle', b'abc')
        z.writestr('SJTU Learning Assistant.app/user', b'original')
    current = tmp_path/'updates/job-new'
    current.mkdir()
    (current/'release.dmg').write_bytes(b'active')
    result = maintain_storage(tmp_path)
    assert result['video-slides'] == 69 and pdf.exists()
    assert result['updates'] > 0 and not (app/'bundle').exists()
    assert (app/'user').read_bytes() == b'edited' and (current/'release.dmg').exists()


def test_legacy_rotation_gzip_recovery_and_vacuum(tmp_path):
    from contextlib import closing
    import sqlite3
    from sjtu_learning_assistant.sqlite_recovery import (
        maintain_sqlite_database, restore_latest_sqlite_backup, sqlite_backup_paths)
    db = tmp_path/'app.db'
    with closing(sqlite3.connect(db)) as conn:
        conn.execute('create table data(id integer primary key)')
    old = tmp_path/'app.db.backup-1'
    old.write_bytes(db.read_bytes())
    os.utime(old, (1, 1))
    maintain_sqlite_database(db)
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute('pragma auto_vacuum').fetchone() == (2,)
    first, second, third = sqlite_backup_paths(db)
    assert not old.exists() and not third.exists()
    assert second.read_bytes()[:2] == b'\x1f\x8b'
    first.write_bytes(first.read_bytes()[:-10])
    assert restore_latest_sqlite_backup(db) == 2
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute('select count(*) from data').fetchone() == (0,)


def test_skip_unverified_cloud_archive(tmp_path):
    root, folder, job, md = checkpoint(tmp_path)
    (folder/'job.json').write_text(json.dumps(dict(job, original_policy='cloud')))
    assert reclaim_recordings(root) == 0


def test_unknown_length_download_stops_at_shared_watermark(tmp_path, monkeypatch):
    import httpx
    from sjtu_learning_assistant.archive_service import ArchiveService, ArchiveError
    from sjtu_learning_assistant.streaming_storage import download_window
    root = tmp_path/'archive'
    recording = tmp_path/'recording-asr/v1'
    chunk = recording/'jobs/job/chunk-000.m4a'
    chunk.parent.mkdir(parents=True)
    chunk.write_bytes(b'12345678')
    directory = root/'Knowledge Markdown/Current Term/.cache/test'
    directory.mkdir(parents=True)
    monkeypatch.setattr('sjtu_learning_assistant.streaming_storage.LIMIT', 4096+10)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=httpx.ByteStream(b'abc')))
    service = ArchiveService(None, archive_root=root,
                             download_client_factory=lambda: httpx.Client(transport=transport))
    with download_window(root, recording), pytest.raises(ArchiveError):
        service._stream_to_temporary('https://objects.example.edu/synthetic', directory)
    assert list(directory.iterdir()) == []
    assert chunk.read_bytes() == b'12345678'
