"""Local maintenance. Only remove known cache files with independent ownership evidence."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time
import zipfile

from . import __version__
from .local_file_lock import exclusive_file_lock
from .path_safety import is_macos_system_alias

DAY = 86400
MEDIA = re.compile(r'(?:source-audio|chunk-00[0-7])\.m4a|source-video-0[0-7]\.mp4')


def safe(path: Path) -> bool:
    return not any((p.is_symlink() and not is_macos_system_alias(p)) or p.is_junction()
                   for p in (path, *path.parents))


def regular(path: Path):
    info = path.lstat()
    if not safe(path) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('缓存文件身份异常')
    return info


def read_record(path: Path) -> dict:
    if regular(path).st_size > 2_000_000:
        raise ValueError('记录过大')
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError('无效记录')
    return value


def digest(path: Path) -> str:
    regular(path)
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def remove(path, before, dry_run):
    after = regular(path)
    if (os.path.samestat(before, after) and before.st_size == after.st_size
            and before.st_mtime_ns == after.st_mtime_ns):
        if not dry_run:
            path.unlink()
        return after.st_size
    return 0


def disk_usage(root: Path, *, media_only=False) -> int:
    if not safe(root) or not root.is_dir():
        return 0
    total = 0
    for parent, dirs, files in os.walk(root, followlinks=False):
        folder = Path(parent)
        dirs[:] = [d for d in dirs if not (folder/d).is_junction() and not (folder/d).is_symlink()]
        for name in files:
            if media_only and not name.endswith(('.mp4', '.download', '.m4a')):
                continue
            try:
                info = (folder / name).lstat()
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
            except FileNotFoundError:
                continue
    return total


def _resolve_kb_target(root, job, *, markdown_root: Path | None = None) -> Path | None:
    kb = Path(job['markdown_root'])
    rel = Path(job['markdown_relative'])
    authorized = read_record(root/'manifest.json')['authorized_markdown_roots']
    if (not kb.is_absolute() or kb.name != 'Knowledge Markdown'
            or str(kb) not in authorized
            or rel.parts[:1] != ('Recordings ASR',) or '..' in rel.parts or rel.suffix != '.md'):
        return None
    if kb.exists():
        target = kb / rel
        return target if target.exists() and regular(target).st_size > 0 and digest(target) == job['markdown_sha256'] else None
    candidates = []
    if markdown_root is not None:
        candidates.append(Path(markdown_root))
    for item in authorized:
        if item != str(kb):
            candidates.append(Path(item))
    candidates.append(root.parent.parent / 'Knowledge Markdown')
    if kb.parent.name:
        candidates.append(root.parent.parent / kb.parent.name / 'Knowledge Markdown')
    seen = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen or not candidate.is_absolute() or candidate.name != 'Knowledge Markdown' or not candidate.is_dir():
            continue
        seen.add(key)
        target = candidate / rel
        try:
            if target.exists() and regular(target).st_size > 0 and digest(target) == job['markdown_sha256']:
                return target
        except (ValueError, OSError):
            continue
    return None


def verified_text(root, job, *, markdown_root: Path | None = None):
    if job['state'] == 'completed':
        if not job['chunks'] or any(c['state'] != 'completed' for c in job['chunks']):
            return False
        return _resolve_kb_target(root, job, markdown_root=markdown_root) is not None
    # A skip/cancellation by itself is never proof of publication.
    if job['request_count'] != 0 or any(
            c.get('history') or c.get('school_task_id') or c.get('attempts') or c['state'] != 'pending'
            for c in job['chunks']):
        return False
    key = hashlib.sha256(job['source_id'].encode()).hexdigest()[:32]
    directory = root.parent.parent/'transcripts'/'v1'/'videos'/key
    record = read_record(directory/'manifest.json')
    if record['source']['source_id'] != job['source_id']:
        return False
    for kind, name in [('raw_vtt', 'raw.vtt'), ('lesson', 'lesson.md')]:
        artifact = record['artifacts'].get(kind, {})
        if artifact.get('path') == name and (directory/name).is_file():
            if kind == 'raw_vtt' and record['raw_sha256'] != artifact['sha256']:
                continue
            if regular(directory/name).st_size and digest(directory/name) == artifact['sha256']:
                return True
    return False


def reclaim_recordings(root: Path, *, only=None, dry_run=False, markdown_root: Path | None = None) -> int:
    from .recording_asr_service import _record, RecordingASRError
    if not safe(root/'state.lock') or not safe(root/'jobs') or not (root/'jobs').is_dir():
        return 0
    freed = 0
    if only is not None and not re.fullmatch('[a-f0-9]{16}', only):
        return 0
    directories = [root/'jobs'/only] if only else (root/'jobs').iterdir()
    for directory in directories:
        if not re.fullmatch('[a-f0-9]{16}', directory.name) or not safe(directory):
            continue
        try:
            files = [p for p in directory.iterdir() if MEDIA.fullmatch(p.name)]
            if not files:
                continue
            with (root/'state.lock').open('rb' if dry_run and os.name != 'nt' else 'a+b') as lock, exclusive_file_lock(lock.fileno()):
                job = read_record(directory/'job.json')
                source = _record(job)['source_id']
                if (hashlib.sha256(source.encode()).hexdigest()[:16] != directory.name
                        or job['state'] not in {'completed', 'skipped_source_text', 'cancelled', 'canceled'}
                        or job.get('import_proof') or not isinstance(job['chunks'], list)
                        or not verified_text(root, job, markdown_root=markdown_root)):
                    continue
                policy = job.get('original_policy', 'knowledge')
                if policy != 'knowledge':
                    receipt = job['original_archive']
                    checksum = job['video_sha256'][receipt['file']]
                    if (policy not in {'cloud', 'local'} or checksum != receipt['sha256']
                            or not re.fullmatch('[a-f0-9]{64}', checksum)):
                        continue
                    if policy == 'local':
                        archived = Path(receipt['local_path'])
                        if not archived.exists() and not archived.is_symlink():
                            resolved_md = _resolve_kb_target(root, job, markdown_root=markdown_root) if job['state'] == 'completed' else None
                            if resolved_md is not None:
                                archive_base = resolved_md.parents[len(Path(job['markdown_relative']).parts)]
                                if receipt.get('local_relative'):
                                    archived = archive_base / receipt['local_relative']
                                elif '学习助手原件' in archived.parts[:-1]:
                                    idx = len(archived.parts) - 1 - archived.parts[:-1][::-1].index('学习助手原件')
                                    archived = archive_base.joinpath(*archived.parts[idx:])
                                elif archive_base.name and archive_base.name in archived.parent.parts:
                                    idx = len(archived.parent.parts) - 1 - archived.parent.parts[::-1].index(archive_base.name)
                                    archived = archive_base.joinpath(*archived.parts[idx + 1:])
                        if digest(archived) != checksum:
                            continue
                    if policy == 'cloud' and (not receipt.get('readback_verified')
                                               or checksum not in receipt['cloud_path'].split('/')):
                        continue
                metadata = {item['file']: item for item in [*job['chunks'], job['audio']]}
                for path in sorted(files, key=lambda p: p.suffix != '.mp4'):
                    info = regular(path)
                    if info.st_mtime > job['updated_at']:
                        continue
                    if path.suffix == '.m4a':
                        expected = metadata.get(path.name)
                        if not expected or info.st_size != expected['bytes'] or digest(path) != expected['sha256']:
                            continue
                    else:
                        # v1 did not store MP4 hashes. Accept only private FFmpeg inputs
                        # predating the job's audio, never arbitrary neighbouring media.
                        if 'source-audio.m4a' not in metadata:
                            continue
                        if policy != 'knowledge' and path.name != job['original_archive']['file']:
                            continue
                        if 'video_sha256' in job:
                            if job['video_sha256'].get(path.name) != digest(path):
                                continue
                        else:
                            with path.open('rb') as stream:
                                if stream.read(8)[4:] != b'ftyp':
                                    continue
                            if info.st_mtime > regular(directory/'source-audio.m4a').st_mtime:
                                continue
                    freed += remove(path, info, dry_run)
        except (RecordingASRError, ValueError, KeyError, OSError, TypeError, AttributeError, RecursionError):
            continue
    return freed


def reclaim_extracted(package, dry_run):
    """Match the updater's unpacked app against the ZIP. Never traverse bundle links."""
    root = package.parent/'extracted'
    if not safe(root) or not root.is_dir() or not zipfile.is_zipfile(package):
        return 0
    freed = 0
    with zipfile.ZipFile(package) as archive:
        for folder, dirs, files in os.walk(root, topdown=False, followlinks=False):
            parent = Path(folder)
            if not safe(parent):
                continue
            for name in files + dirs:
                path = parent/name
                relative = path.relative_to(root).as_posix()
                if not relative.startswith('SJTU Learning Assistant.app/'):
                    continue
                try:
                    member = archive.getinfo(relative)
                    if path.is_symlink():
                        if (stat.S_ISLNK(member.external_attr >> 16) and member.file_size < 4096
                                and archive.read(member) == os.fsencode(os.readlink(path)) and not dry_run):
                            path.unlink()
                    else:
                        info = regular(path)
                        if member.file_size == info.st_size:
                            with archive.open(member) as stream:
                                if hashlib.file_digest(stream, 'sha256').hexdigest() == digest(path):
                                    freed += remove(path, info, dry_run)
                except (KeyError, OSError, ValueError):
                    continue
            if not dry_run and (parent == root or parent.is_relative_to(root/'SJTU Learning Assistant.app')):
                try:
                    parent.rmdir()
                except OSError:
                    pass
    return freed


def reclaim_updates(root: Path, *, dry_run=False) -> int:
    from .update_service import compare_versions, UpdateServiceError
    freed = 0
    if not safe(root) or not root.is_dir():
        return 0
    for directory in root.iterdir():
        if not re.fullmatch(r'job-[\w-]+', directory.name) or not safe(directory):
            continue
        try:
            installed = False
            if (directory/'install.json').exists():
                version = read_record(directory/'install.json')['version']
                installed = compare_versions(__version__, version) >= 0
            for path in directory.iterdir():
                if path.name not in {'release.zip', 'release.dmg'} and not re.fullmatch(
                        r'SJTU-Learning-Assistant-\d+\.\d+\.\d+(-[\w.-]+)?-Windows-x64-Setup\.exe', path.name):
                    continue
                info = regular(path)
                if installed or info.st_mtime < time.time() - 14*DAY:
                    if path.name == 'release.zip':
                        freed += reclaim_extracted(path, dry_run)
                    freed += remove(path, info, dry_run)
        except (ValueError, KeyError, OSError, UpdateServiceError, zipfile.BadZipFile):
            continue
    return freed


def reclaim_slides(root: Path, *, dry_run=False) -> int:
    freed = 0
    if not safe(root):
        return 0
    for path in root.glob('v1/*/*/*.image'):
        if not re.fullmatch(r'v1/[0-9a-f]{64}/[0-9a-f]{64}/[0-9]+\.image', path.relative_to(root).as_posix()):
            continue
        try:
            info = regular(path)
            checksum = path.with_name(path.name+'.sha256')
            check = regular(checksum)
            if (max(info.st_mtime, check.st_mtime) < time.time()-30*DAY and check.st_size == 64
                    and digest(path).encode() == checksum.read_bytes()):
                size = remove(path, info, dry_run)
                if size:
                    freed += size + remove(checksum, check, dry_run)
        except (OSError, ValueError):
            continue
    return freed


def maintain_storage(profile: Path, *, dry_run=False):
    results = {}
    for name, suffix, clean in (
        ('recording-asr', 'v1', reclaim_recordings), ('updates', '', reclaim_updates),
        ('video-slides', '', reclaim_slides)):
        try:
            results[name] = clean(profile/name/suffix, dry_run=dry_run)
        except OSError:
            results[name] = 0
    return results
