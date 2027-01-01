"""Temporary-only real-file benchmark. Run with the project Python, from any cwd.

--legacy embeds only the pre-optimization shared quota window for reproducibility;
without that flag the installed production window is used. No network/model/DB.
File metadata counters count Python OS-facing operations, not raw kernel syscalls.
"""
import argparse
from collections import Counter
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import sys
import tempfile
import time
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant import streaming_storage as storage
from sjtu_learning_assistant.archive_service import ArchiveService
from sjtu_learning_assistant.storage_management import disk_usage, safe
import httpx


@contextmanager
def legacy_window(archive, recording, *, retained=()):
    cache = archive/'Knowledge Markdown'/'Current Term'/'.cache'
    if not safe(cache) or not safe(recording) or storage.low_power():
        raise RuntimeError('unsafe benchmark fixture')
    candidates = {p for p in retained if p != cache and p.is_relative_to(cache) and '..' not in p.parts and safe(p) and p.is_dir()}
    dirs = {p for p in candidates if candidates.isdisjoint(p.parents)}
    def available():
        used = disk_usage(cache) - sum(disk_usage(p) for p in dirs)
        used += min(disk_usage(recording/'jobs', media_only=True), storage.LIMIT // 4)
        return min(storage.LIMIT - max(0, used), storage.free_after_reserve(cache), storage.free_after_reserve(recording))
    with storage._gate:
        guard = recording.parent/'.stream.lock'
        guard.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not safe(guard):
            raise ValueError('unsafe benchmark lock')
        with guard.open('a+b') as stream, storage.exclusive_file_lock(stream.fileno()):
            token = storage._budget.set(available)
            try:
                storage.remaining(storage.LIMIT)
                yield
            finally:
                storage._budget.reset(token)


class Entry:
    def __init__(self, entry, counts):
        self.entry, self.counts = entry, counts
    def __getattr__(self, name):
        return getattr(self.entry, name)
    def stat(self, *args, **kwargs):
        self.counts['direntry_stat'] += 1
        return self.entry.stat(*args, **kwargs)
    def __fspath__(self):
        return self.entry.path


@contextmanager
def counters():
    counts = Counter()
    real_scan = os.scandir
    class Scan:
        def __init__(self, *args, **kw):
            self.it = real_scan(*args, **kw)
            counts['scandir'] += 1
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.it.close()
        def __iter__(self):
            return self
        def __next__(self):
            return Entry(next(self.it), counts)
        def close(self):
            self.it.close()
    def count(name, func):
        def inner(*args, **kw):
            counts[name] += 1
            return func(*args, **kw)
        return inner
    with ExitStack() as s:
        s.enter_context(patch.object(os, 'scandir', Scan))
        for name in ('stat', 'lstat', 'statvfs'):
            if hasattr(os, name):
                s.enter_context(patch.object(os, name, count(name, getattr(os, name))))
        s.enter_context(patch.object(shutil, 'disk_usage', count('physical_read', shutil.disk_usage)))
        yield counts


def measure(window, archive, recording, retained, cache, jobs, transfers, chunks):
    payload = b'x' * (65536 * chunks)
    transport = httpx.MockTransport(lambda req: httpx.Response(200, stream=httpx.ByteStream(payload)))
    service = ArchiveService(None, archive_root=archive,
                             download_client_factory=lambda: httpx.Client(transport=transport, trust_env=False))
    service._fetch_download_url = lambda _: 'https://fixture.invalid/never-sent'
    start = time.perf_counter()
    transferred = 0
    with counters() as counts:
        for i in range(transfers):
            folder = cache/f'live-{i}'
            folder.mkdir()
            with window(archive, recording, retained=retained):
                assert storage.remaining(len(payload) + 4096) == len(payload) + 4096
                target, size, digest = service.download_temporary(str(i), folder, len(payload))
                assert size == len(payload) and digest == hashlib.sha256(payload).hexdigest()
                shutil.rmtree(folder)
                transferred += size
    return {'seconds': round(time.perf_counter() - start, 4), 'transferred': transferred, **dict(counts)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--legacy', action='store_true')
    ap.add_argument('--entries', type=int, default=1024)
    ap.add_argument('--transfers', type=int, default=4)
    ap.add_argument('--chunks', type=int, default=4)
    ap.add_argument('--repeats', type=int, default=3)
    args = ap.parse_args()
    if not (1 <= args.entries <= 8192 and 1 <= args.transfers <= 20 and 1 <= args.repeats <= 10 and 1 <= args.chunks <= 64):
        ap.error('bounded temporary fixtures only')
    with tempfile.TemporaryDirectory(prefix='sjtu-storage-bench-') as td:
        base = Path(td).resolve()
        archive, recording = base/'archive', base/'recording/v1'
        cache = archive/'Knowledge Markdown/Current Term/.cache'
        jobs = recording/'jobs'
        retained = []
        for i in range(args.entries):
            temp = cache/f'item-{i}'/'token'
            temp.mkdir(parents=True)
            (temp/'source.bin').write_bytes(b'c' * 128)
            if i % 4 == 0:
                retained.append(temp)
            rec = jobs/f'job-{i}'
            rec.mkdir(parents=True)
            (rec/'chunk-000.m4a').write_bytes(b'r' * 256)
            (rec/'job.json').write_text('{}')
        with patch.object(storage, 'low_power', lambda: False):
            window = legacy_window if args.legacy else storage.download_window
            runs = [measure(window, archive, recording, retained, cache, jobs, args.transfers, args.chunks)
                    for _ in range(args.repeats)]
        print(json.dumps({'legacy_window': args.legacy, 'cache_items': args.entries, 'recording_jobs': args.entries,
                          'retained': len(retained), 'transfers': args.transfers, 'chunks_per_transfer': args.chunks,
                          'median_seconds': statistics.median(r['seconds'] for r in runs), 'runs': runs}, ensure_ascii=False))

if __name__ == '__main__':
    main()
