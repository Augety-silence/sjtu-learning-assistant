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
    from sjtu_learning_assistant.archive_service import ArchiveService
    from sjtu_learning_assistant.streaming_storage import download_window, StoragePaused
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
    with download_window(root, recording), pytest.raises(StoragePaused) as exc:
        service._stream_to_temporary('https://objects.example.edu/synthetic', directory)
    assert exc.value.file_specific
    assert list(directory.iterdir()) == []
    assert chunk.read_bytes() == b'12345678'


def test_protected_recording_media_cannot_starve_course_cache(tmp_path, monkeypatch):
    from sjtu_learning_assistant.streaming_storage import download_window, remaining
    root = tmp_path/'archive'
    recording = tmp_path/'recording-asr/v1'
    chunk = recording/'jobs/job/chunk-000.m4a'
    chunk.parent.mkdir(parents=True)
    chunk.write_bytes(b'x' * 3000)
    monkeypatch.setattr('sjtu_learning_assistant.streaming_storage.LIMIT', 4096 + 10)
    with download_window(root, recording):
        # Only LIMIT // 4 of protected recording media counts toward the shared cap.
        assert remaining(10_000) == (4096 + 10) - (4096 + 10) // 4


def test_retained_failed_cache_does_not_starve_active_downloads(tmp_path, monkeypatch):
    from sjtu_learning_assistant.streaming_storage import download_window, remaining
    root = tmp_path/'archive'
    cache = root/'Knowledge Markdown/Current Term/.cache'
    retained = cache/'failed-job/token'
    retained.mkdir(parents=True)
    (retained/'source.bin').write_bytes(b'x' * 3000)
    active = cache/'active-job/token'
    active.mkdir(parents=True)
    (active/'source.bin').write_bytes(b'y' * 100)
    monkeypatch.setattr('sjtu_learning_assistant.streaming_storage.LIMIT', 4096 + 10)
    (retained/'nested').mkdir()
    (retained/'nested'/'data').write_bytes(b'z' * 50)
    with download_window(root, retained=(retained, retained, retained/'nested')):
        assert remaining(10_000) == (4096 + 10) - 100


def test_real_free_space_is_checked_even_for_excluded_cache(tmp_path, monkeypatch):
    from sjtu_learning_assistant.streaming_storage import download_window, StoragePaused
    monkeypatch.setattr('sjtu_learning_assistant.streaming_storage.free_after_reserve', lambda _: 0)
    with pytest.raises(StoragePaused), download_window(tmp_path):
        pytest.fail('不应开始下载')


@pytest.mark.parametrize('failure', ['enospc', 'quota', 'sqlite_full', 'eio'])
def test_actual_disk_pressure_is_retryable_without_masking_io_error(failure):
    import errno
    import sqlite3
    from sqlalchemy.exc import OperationalError
    from sjtu_learning_assistant.streaming_storage import StoragePaused, pause_on_disk_pressure

    if failure == 'sqlite_full':
        cause = sqlite3.OperationalError('database or disk is full')
        cause.sqlite_errorcode = sqlite3.SQLITE_FULL
        error = OperationalError('test', (), cause)
    else:
        error = OSError({'enospc': errno.ENOSPC, 'quota': getattr(errno, 'EDQUOT', errno.ENOSPC),
                         'eio': errno.EIO}[failure], 'synthetic')
    with pytest.raises(OSError if failure == 'eio' else StoragePaused) as exc, pause_on_disk_pressure():
        raise error
    if failure == 'eio':
        assert exc.value is error
    else:
        assert exc.value.file_specific and exc.value.__cause__ is error


@pytest.mark.skipif(os.name == 'nt', reason='POSIX directory sync')
def test_local_original_retries_failed_directory_sync_without_copy_or_deletion(tmp_path, monkeypatch):
    import errno
    from sjtu_learning_assistant import streaming_storage as storage

    source = tmp_path/'source.bin'
    source.write_bytes(b'original')
    root = tmp_path/'archive'
    expected = sha(source.read_bytes())
    dest = root/'学习助手原件'/expected[:16]/'course.txt'
    sync = storage.sync_directory_chain
    def interrupted(directory, archive):
        assert (directory, archive) == (dest.parent, root)
        assert dest.read_bytes() == source.read_bytes() and not os.path.samefile(dest, source)
        raise OSError(errno.ENOSPC, 'synthetic fsync failure')

    with monkeypatch.context() as fault:
        fault.setattr(storage, 'sync_directory_chain', interrupted)
        with pytest.raises(storage.StoragePaused) as exc, storage.pause_on_disk_pressure():
            storage.place_original(source, root, dest.name, expected, 'local', None)
        assert exc.value.file_specific
    # Also simulate a process dying before unlinking the staging name. Its unknown
    # link must survive; the durable archive can still be verified without a new copy.
    old_staging = dest.with_name('.sjtu-original-interrupted')
    os.link(dest, old_staging)
    inode = dest.stat().st_ino
    monkeypatch.setattr(storage, 'free_after_reserve', lambda _: 0)
    synced = []
    def track(directory, archive):
        synced.append((directory, archive))
        sync(directory, archive)
    monkeypatch.setattr(storage, 'sync_directory_chain', track)
    result = storage.place_original(source, root, dest.name, expected, 'local', None)
    assert result['local_path'] == str(dest) and result['sha256'] == expected
    assert synced == [(dest.parent, root)] and dest.stat().st_ino == inode
    assert source.read_bytes() == old_staging.read_bytes() == dest.read_bytes() == b'original'


@pytest.mark.parametrize('fits', [False, True])
def test_local_original_keeps_reserve_and_never_removes_source(tmp_path, monkeypatch, fits):
    from sjtu_learning_assistant import streaming_storage as storage

    source = tmp_path/'source.bin'
    source.write_bytes(b'original')
    root = tmp_path/'archive'
    expected = sha(source.read_bytes())
    dest = root/'学习助手原件'/expected[:16]/'course.txt'
    monkeypatch.setattr(storage, 'free_after_reserve', lambda _: source.stat().st_size - int(not fits))
    if fits:
        result = storage.place_original(source, root, dest.name, expected, 'local', None)
        assert result['local_path'] == str(dest) and not os.path.samefile(source, dest)
    else:
        with pytest.raises(storage.StoragePaused) as exc:
            storage.place_original(source, root, dest.name, expected, 'local', None)
        assert exc.value.file_specific
        assert list(dest.parent.iterdir()) == []
    assert source.read_bytes() == b'original'


def test_canvas_receipt_survives_sync_failure_without_overwriting(tmp_path, monkeypatch):
    import errno
    from sjtu_learning_assistant import streaming_storage as storage
    from sjtu_learning_assistant.archive_service import ArchiveService, ArchiveSizeExceeded, MAX_DOWNLOAD_BYTES

    service = ArchiveService(None, archive_root=tmp_path)
    cache = tmp_path/'cache'
    cache.mkdir()
    payload = b'synthetic Canvas original'
    observed = sha(payload)
    monkeypatch.setattr(service, '_fetch_download_url', lambda _: 'synthetic')
    def stage(url, directory, *, checkpoint):
        checkpoint()
        assert url == 'synthetic' and directory == cache
        path = directory/'.synthetic-download'
        path.write_bytes(payload)
        return path, len(payload), observed
    monkeypatch.setattr(service, '_stream_to_temporary', stage)
    with pytest.raises(ArchiveSizeExceeded):
        service.download_temporary('id', cache, MAX_DOWNLOAD_BYTES + 1)
    assert not list(cache.iterdir())

    def interrupted(directory, root):
        assert directory == cache and root == tmp_path
        assert (cache/'source.bin').read_bytes() == payload
        assert (cache/'download.json').is_file()
        raise OSError(errno.ENOSPC, 'synthetic fsync failure')
    monkeypatch.setattr(storage, 'sync_directory_chain', interrupted)
    with pytest.raises(storage.StoragePaused) as exc, storage.pause_on_disk_pressure():
        service.download_temporary('id', cache, len(payload))
    assert exc.value.file_specific
    assert {p.name for p in cache.iterdir()} == {'source.bin', 'download.json'}
    assert (cache/'source.bin').read_bytes() == payload
    assert json.loads((cache/'download.json').read_bytes()) == dict(source_id='id', size=len(payload), sha256=observed)


@pytest.mark.parametrize('event', ['physical_drop', 'external_logical', 'short_write'])
def test_live_chunk_accounting_and_external_changes(tmp_path, monkeypatch, event):
    from sjtu_learning_assistant import streaming_storage as storage

    cache = tmp_path/'Knowledge Markdown/Current Term/.cache'
    cache.mkdir(parents=True)
    external = cache/'existing'
    external.write_bytes(b'a')
    monkeypatch.setattr(storage, 'LIMIT', 8192)
    headroom = [1_000_000]
    monkeypatch.setattr(storage, 'free_after_reserve', lambda _: headroom[0])
    monkeypatch.setattr(storage._StreamMeter, 'RECHECK_BYTES', 4)
    with storage.download_window(tmp_path):
        meter = storage._StreamMeter(cache, receipt_bytes=4096)
        with (cache/'stream').open('wb') as stream:
            meter.write(stream, b'ab')
            if event == 'short_write':
                class Short:
                    def fileno(self): return stream.fileno()
                    def write(self, data): return 0
                with pytest.raises(OSError, match='写入不完整'):
                    meter.write(Short(), b'x')
            else:
                if event == 'physical_drop':
                    headroom[0] = 4096
                else:
                    with external.open('ab') as out:
                        out.write(b'e' * 4092)  # existing inode grows; no directory mtime shortcut
                with pytest.raises(storage.StoragePaused) as exc:
                    meter.write(stream, b'cd')
                assert exc.value.file_specific
            assert meter.written == 2
    assert (cache/'stream').read_bytes() == b'ab' and external.exists()


def test_mixed_tree_admission_is_exact_and_never_follows_or_deletes_links(tmp_path, monkeypatch):
    from sjtu_learning_assistant import streaming_storage as storage

    cache = tmp_path/'archive/Knowledge Markdown/Current Term/.cache'
    rec = tmp_path/'profile/recording'
    (cache/'failed').mkdir(parents=True)
    (cache/'active').mkdir()
    (cache/'failed/source.bin').write_bytes(b'r' * 300)
    (cache/'active/source.bin').write_bytes(b'a' * 17)
    (rec/'jobs/1').mkdir(parents=True)
    (rec/'jobs/1/part.m4a').write_bytes(b'm' * 100)
    (rec/'jobs/1/notes.txt').write_bytes(b'n' * 999)
    (cache/'link').symlink_to(rec/'jobs', target_is_directory=True)
    monkeypatch.setattr(storage, 'LIMIT', 100)
    monkeypatch.setattr(storage, 'free_after_reserve', lambda _: 1000)
    with storage.download_window(tmp_path/'archive', rec, retained=[cache/'failed', cache/'failed']):
        assert storage.remaining(10) == 10
        assert storage.remaining(100) == 100 - 17 - 25
        (cache/'active/source.bin').write_bytes(b'a' * 80)
        with pytest.raises(storage.StoragePaused) as exc:
            storage.remaining(1)
        assert not exc.value.file_specific
    assert (cache/'link').is_symlink() and (cache/'failed/source.bin').stat().st_size == 300


def _independent_window(archive, recording, connection):
    from sjtu_learning_assistant import streaming_storage as storage
    storage.LIMIT = 1000
    storage.low_power = lambda: False
    storage.free_after_reserve = lambda _: 1000
    connection.send('ready')
    with storage.download_window(archive, recording):
        connection.send(storage.remaining(1000))
    connection.close()


def test_next_process_rechecks_latest_tree_after_same_profile_lock(tmp_path, monkeypatch):
    import multiprocessing
    from sjtu_learning_assistant import streaming_storage as storage
    root, recording = tmp_path/'archive', tmp_path/'recording/v1'
    cache = root/'Knowledge Markdown/Current Term/.cache'
    (cache/'deep').mkdir(parents=True)
    data = cache/'deep/existing'
    data.write_bytes(b'a')
    monkeypatch.setattr(storage, 'LIMIT', 1000)
    monkeypatch.setattr(storage, 'free_after_reserve', lambda _: 1000)
    ctx = multiprocessing.get_context('spawn')
    recv, send = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_independent_window, args=(root, recording, send))
    try:
        with storage.download_window(root, recording):
            proc.start()
            send.close()
            assert recv.poll(15) and recv.recv() == 'ready'
            assert not recv.poll(.2)  # independent process waits on the profile file lock
            with data.open('ab') as out:
                out.write(b'b'*199)
        assert recv.poll(15) and recv.recv() == 800
        proc.join(10)
        assert proc.exitcode == 0 and data.stat().st_size == 200
    finally:
        if proc.is_alive():
            proc.terminate()
            proc.join(5)
        recv.close()
        send.close()


@pytest.mark.parametrize('shared', [True, False])
def test_meter_final_zero_receipt_and_manual_scope(tmp_path, monkeypatch, shared):
    from contextlib import nullcontext
    from sjtu_learning_assistant import streaming_storage as storage
    cache = tmp_path/'Knowledge Markdown/Current Term/.cache'
    cache.mkdir(parents=True)
    headroom = [10_000]
    monkeypatch.setattr(storage, 'free_after_reserve', lambda _: headroom[0])
    with storage.download_window(tmp_path) if shared else nullcontext():
        meter = storage._StreamMeter(cache, receipt_bytes=0)
        with (cache/'staging').open('wb') as stream:
            meter.write(stream, b'test')
            headroom[0] = 0
            if shared:
                with pytest.raises(storage.StoragePaused) as exc:
                    meter.finish(stream)
                assert exc.value.file_specific
            else:
                # Manual transfers retain their caller's policy; meter doesn't claim
                # or invalidate a shared-admission guarantee that never applied.
                meter.finish(stream)
        assert meter.written == 4 and (cache/'staging').read_bytes() == b'test'
