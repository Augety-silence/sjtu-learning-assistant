"""可重启的分学期资料基础 MD 队列，与付费课件编译独立。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import httpx
import json
import os
from pathlib import Path, PurePosixPath
import stat
import threading
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from .archive_service import ArchiveSizeExceeded
from .cloud_storage.errors import CloudAuthError, CloudIntegrityError, CloudNetworkError, CloudNotFoundError
from .course_scope import latest_term_courses, term_identity, scoped_database_ids
from .streaming_storage import (download_window, place_original, StoragePaused, low_power, remaining,
                                is_disk_pressure, pause_on_disk_pressure, sync_directory_chain)
from .models import Course, CourseFile, SyncState
from .path_safety import is_macos_system_alias

SOURCE = 'current-term-md'
OUTPUT = 'Knowledge Markdown/Current Term'
MAX_FILE_BYTES = 500 * 1024**2
CONVERSION_REVISION = 'local-text-html-ipynb-20261220-v1'

# Public dependency labels, never raw provider errors, credentials or filesystem paths.
_WAKE_ON = {
    'unsupported_format': ('source_version', 'converter_revision'),
    'content_unreadable': ('source_version', 'converter_revision'),
    'too_large': ('source_version',), 'auth_required': ('cloud_credentials',),
    'cloud_not_found': ('remote_identity', 'source_version'),
    'cloud_integrity': ('remote_identity', 'source_version'),
    'network_error': ('retry_deadline',), 'storage_paused': ('space_available',),
    'verification_failed': ('manual_review',), 'transfer_failed': ('manual_review',),
    'conversion_failed': ('manual_review',),
}
_MATERIAL_LIMIT = 50


def _iso_utc(stamp):
    if stamp is None:
        return None
    return stamp.replace(tzinfo=stamp.tzinfo or timezone.utc).astimezone(timezone.utc).isoformat()


def _is_network_error(exc):
    seen = set()
    current = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (TimeoutError, ConnectionError, CloudNetworkError, httpx.HTTPError)):
            return True
        current = current.__cause__ or current.__context__
    return False


def _resolve_archived_path(root: Path, stored, *, expected_relative=None, known_roots=()) -> Path:
    root = Path(root)
    if expected_relative:
        try:
            return safe_path(root, expected_relative)
        except ValueError:
            pass
    if not stored:
        raise ValueError('本地归档路径无效。')
    raw = Path(stored)
    if not raw.is_absolute():
        return safe_path(root, raw.as_posix())
    if raw.is_relative_to(root):
        return safe_path(root, raw.relative_to(root).as_posix())
    try:
        resolved_root = root.resolve()
        if raw.is_relative_to(resolved_root):
            return safe_path(root, raw.relative_to(resolved_root).as_posix())
        if raw.exists() and raw.resolve().is_relative_to(resolved_root):
            return safe_path(root, raw.resolve().relative_to(resolved_root).as_posix())
    except OSError:
        pass
    for old_root in known_roots or ():
        if not old_root:
            continue
        try:
            old = Path(old_root)
            if old.is_absolute() and raw.is_relative_to(old):
                return safe_path(root, raw.relative_to(old).as_posix())
        except (ValueError, OSError):
            continue
    parts = raw.parts
    if '学习助手原件' in parts[:-1]:
        idx = len(parts) - 1 - parts[:-1][::-1].index('学习助手原件')
        return safe_path(root, PurePosixPath(*parts[idx:]).as_posix())
    if root.name and root.name in raw.parent.parts:
        parent_parts = raw.parent.parts
        idx = len(parent_parts) - 1 - parent_parts[::-1].index(root.name)
        rel = PurePosixPath(*parts[idx + 1:]).as_posix()
        candidate = safe_path(root, rel)
        if candidate.exists() or candidate.is_symlink():
            return candidate
    raise ValueError('临时转换路径越界。')


def _conversion_failure(exc):
    from .document_text import DocumentTextError
    if isinstance(exc, (DocumentTextError, UnicodeError)):
        return 'content_unreadable'
    return 'conversion_failed'


def _material_state(root, key, file, job, observed=None, *, known_roots=()):
    """Report receipts and verified results, never infer Markdown from original availability."""
    job = job or {}
    job_roots = tuple(dict.fromkeys(r for r in (*known_roots, job.get('root')) if r))
    receipt = job.get('original_archive') or {}
    local_claimed = bool(receipt.get('local_path') or file.download_status == 'downloaded')
    if local_claimed and job.get('state') == 'failed':
        local_exists = False
        for candidate, rel in ((receipt.get('local_path'), receipt.get('local_relative')), (file.local_path, None)):
            if not candidate and not rel:
                continue
            try:
                p = _resolve_archived_path(root, candidate, expected_relative=rel, known_roots=job_roots)
                if p.is_file() and not p.is_symlink():
                    local_exists = True
                    break
            except (ValueError, OSError):
                pass
        if not local_exists:
            local_claimed = False
    original = ('local' if local_claimed
                else 'cloud' if cloud_source(file) or receipt.get('cloud_path')
                else 'cached' if job.get('temporary_fingerprint') and not job.get('cleaned') else 'available')
    md, code = 'pending', None
    state = job.get('state')
    if state in {'complete', 'retained'}:
        md = 'ready'
    elif state == 'unsupported' or job.get('conversion_status') == 'unsupported':
        md, code = 'unsupported', 'unsupported_format'
    elif state in {'failed', 'archived_only'}:
        code = job.get('transfer_error') or job.get('failure_code') or 'conversion_failed'
        md = 'blocked' if job.get('transfer_error') else 'failed'
        try:
            if not job.get('cleaned') and job.get('temporary_path') and job.get('state') == 'failed':
                # Only a stat during an unchanged scan; all re-conversions still hash
                # the retained source before consuming the new converter revision.
                p = safe_path(root, job['temporary_path'])
                st = p.lstat()
                fp = job['temporary_fingerprint']
                if not stat.S_ISREG(st.st_mode) or [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns] != fp['identity']:
                    raise ValueError('缓存原件发生变化。')
        except (OSError, ValueError, KeyError, TypeError):
            original, md, code = 'unverified', 'unverified', 'verification_failed'
    if observed:
        original = observed.get('original_status', original)
        md = observed.get('md_status', md)
        code = observed.get('failure_code', code)
    if code is not None and code not in _WAKE_ON:
        code = 'verification_failed'
    wake_on = _WAKE_ON.get(code, ())
    if code == 'network_error' and max(job.get('transfer_attempts') or 0, job.get('attempts') or 0) >= 3:
        wake_on = ('manual_review',)
    name = str(file.display_name or file.filename or '资料').replace('\\', '/').split('/')[-1]
    name = ''.join(c for c in name if c.isprintable())[:120] or '资料'
    return dict(id=key, name=name, original_status=original, md_status=md, failure_code=code, wake_on=list(wake_on))


def cloud_source(file):
    """只对已有归档登记选云盘；普通未下载课件仍走 Canvas。"""
    return bool(file.cloud_path and file.cloud_backed_up_at is not None and file.cloud_size is not None)


def cloud_identity(file):
    if not cloud_source(file):
        return None
    # 不把云盘路径写入任务记录；绑定路径、大小和云备份时间。内容哈希独立校验。
    values = [file.cloud_path, file.cloud_size, _iso_utc(file.cloud_backed_up_at)]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def transfer_failure(exc):
    if isinstance(exc, ArchiveSizeExceeded):
        return 'too_large', '原件超过 500 MiB 后台安全上限。'
    if isinstance(exc, CloudAuthError):
        return 'auth_required', '交大云盘未连接或授权已失效。'
    if isinstance(exc, CloudNotFoundError):
        return 'cloud_not_found', '登记的云盘原件不可用。'
    if isinstance(exc, CloudIntegrityError):
        return 'cloud_integrity', '云盘原件校验失败，未归档。'
    if isinstance(exc, CloudNetworkError) or _is_network_error(exc):
        return 'network_error', '交大云盘读取中断，稍后重试。'
    return 'transfer_failed', '本地原件归档未完成。'


def safe_path(root: Path, relative: str = '') -> Path:
    root = Path(root)
    parts = PurePosixPath(relative).parts
    if not root.is_absolute() or PurePosixPath(relative).is_absolute() or any(p in {'.', '..'} for p in parts) or '\\' in relative or '\0' in relative:
        raise ValueError('临时转换路径无效。')
    path = root.joinpath(*parts)
    if any(p.is_symlink() and not is_macos_system_alias(p) for p in (path, *path.parents)):
        raise ValueError('临时转换路径包含符号链接，已停止。')
    # 逐层拒绝用户符号链接后，禁止..的相对路径始终在同一root内。
    # 保留Windows junction的解析校验；Unix不用为每张资源重复双resolve。
    if not path.is_relative_to(root) or os.name == 'nt' and not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('临时转换路径越界。')
    return path


def file_fingerprint(path: Path) -> dict:
    from .knowledge_read_cache import current_read_cache
    cache = current_read_cache()
    if cache is not None:
        return cache.fingerprint(path, MAX_FILE_BYTES)
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
    try:
        stream = os.fdopen(fd, 'rb')
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    with stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            raise ValueError('转换对象不是普通文件或超过上限。')
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
        final = os.fstat(stream.fileno())
        identity = lambda s: [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]
        if identity(info) != identity(final):
            raise ValueError('校验期间文件发生变化，已保留。')
    return dict(size=info.st_size, sha256=digest.hexdigest(), identity=identity(info))


def version_of(file: CourseFile) -> str:
    stamp = _iso_utc(file.source_updated_at)
    value = [file.source_id, file.course_id, stamp, file.size, file.display_name, file.filename]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def latest_ids(session) -> set[int]:
    rows = [dict(course.raw_data or {}, id=course.id, term_name=course.term_name)
            for course in session.scalars(select(Course))]
    selected = latest_term_courses(rows)
    # 无可靠学期时绝不把所有历史课程作为后备下载范围。
    return set() if selected is rows else {row['id'] for row in selected}


def selected_ids(session, scope):
    if scope == 'current_term':
        return latest_ids(session)
    if scope == 'all_unfinished':
        return set(session.scalars(select(Course.id)))
    return scoped_database_ids(session, scope) or set()


def _job_has_artifact(root: Path, job: dict, known_roots=()) -> bool:
    for rel in (job.get('md_path'), job.get('temporary_path')):
        if not rel:
            continue
        try:
            if safe_path(root, rel).exists():
                return True
        except (ValueError, OSError):
            pass
    receipt = job.get('original_archive') or {}
    if receipt.get('local_path') or receipt.get('local_relative'):
        try:
            p = _resolve_archived_path(
                root,
                receipt.get('local_path'),
                expected_relative=receipt.get('local_relative'),
                known_roots=tuple(dict.fromkeys(r for r in (*known_roots, job.get('root')) if r)),
            )
            if p.exists():
                return True
        except (ValueError, OSError):
            pass
    return False


def _jobs(session, root: Path) -> dict[str, dict]:
    root = Path(root)
    result = {}
    foreign = []
    seen_identities = set()
    scan_root = None
    for key, cursor in session.execute(select(SyncState.resource, SyncState.cursor).where(
            SyncState.source == SOURCE)):
        try:
            job = json.loads(cursor or '')
        except (ValueError, TypeError, RecursionError):
            continue
        if type(job) is not dict:
            continue
        if key == 'scan':
            if isinstance(job.get('root'), str):
                scan_root = job['root']
            continue
        if job.get('schema') == 1 and job.get('key') == key:
            if job.get('root') == str(root):
                result[key] = job
                if job.get('source_id') and job.get('version'):
                    seen_identities.add((job['source_id'], job['version']))
            elif isinstance(job.get('root'), str) and job.get('source_id') and job.get('version'):
                expected = hashlib.sha256(
                    (job['root'] + '\0' + str(job['source_id']) + '\0' + str(job['version'])).encode()
                ).hexdigest()
                if key == expected:
                    foreign.append((key, job))
    for key, job in foreign:
        ident = (job['source_id'], job['version'])
        if ident in seen_identities:
            continue
        known = (scan_root,) if scan_root else ()
        if _job_has_artifact(root, job, known_roots=known):
            result[key] = job
            seen_identities.add(ident)
    return result


def verify_md(root: Path, job: dict, *, full: bool = False, inventory_cache=None) -> Path:
    """仅清单复扫允许命中已确认正文；发布、清理与首次校验始终重新读取。"""
    path = safe_path(root, job['md_path'])
    from contextlib import nullcontext
    from .knowledge_read_cache import read_scope
    from .compiled_knowledge import _read_bytes, CompiledKnowledgeError
    expected = job['md_fingerprint']
    try:
        before = path.stat(follow_symlinks=False)
        signature = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns,
                     expected['size'], expected['sha256'])
        # Windows 的路径 ctime 不可靠；刚写入或修改的文件也不接受元数据快路径。
        cacheable = (not full and inventory_cache is not None and os.name != 'nt'
                     and stat.S_ISREG(before.st_mode) and before.st_size == expected['size']
                     and time.time_ns() - max(before.st_mtime_ns, before.st_ctime_ns) >= 50_000_000)
        if not cacheable or inventory_cache.get(path) != signature:
            # 用同一批字节核验哈希和可读性，发布和删除前不复用只读缓存。
            with (read_scope(None) if full else nullcontext()):
                payload = _read_bytes(path, 24 * 1024**2)
            after = path.stat(follow_symlinks=False)
            if (not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns
                    or before.st_ctime_ns != after.st_ctime_ns or after.st_size != len(payload)
                    or len(payload) != expected['size'] or hashlib.sha256(payload).hexdigest() != expected['sha256']):
                raise ValueError('MD 内容发生变化；临时原件已保留。')
            if not payload.decode('utf-8').strip():
                raise ValueError('MD 为空或不可读；临时原件已保留。')
            if cacheable:
                if len(inventory_cache) >= 4096 and path not in inventory_cache:
                    del inventory_cache[next(iter(inventory_cache))]
                inventory_cache[path] = signature
    except (CompiledKnowledgeError, UnicodeError) as exc:
        raise ValueError('MD 不可读；临时原件已保留。') from exc
    for relative, expected_asset in job.get('assets', {}).items():
        asset = safe_path(root, relative)
        if full:
            with read_scope(None):
                actual_asset = file_fingerprint(asset)
            if any(actual_asset[k] != expected_asset[k] for k in ('size', 'sha256')):
                raise ValueError('MD 资源校验失败；临时原件已保留。')
        else:
            try:
                asset_info = asset.lstat()
            except OSError as exc:
                raise ValueError('MD 资源不可用。') from exc
            if not stat.S_ISREG(asset_info.st_mode) or asset_info.st_size != expected_asset['size']:
                raise ValueError('MD 资源不可用。')
    return path


def local_original(root: Path, file: CourseFile, *, known_roots=()) -> Path:
    if file.download_status != 'downloaded' or not file.local_path:
        raise ValueError('已下载原件状态发生变化，保留知识稿。')
    path = _resolve_archived_path(root, file.local_path, known_roots=known_roots)
    relative = path.relative_to(root).as_posix()
    if PurePosixPath(relative).parts[:1] == ('Knowledge Markdown',):
        raise ValueError('知识输出不能再次作为本地原件。')
    return path


def verify_local_original(root: Path, file: CourseFile, job: dict) -> Path:
    known_roots = (job['root'],) if isinstance(job.get('root'), str) else ()
    path = local_original(root, file, known_roots=known_roots)
    actual = file_fingerprint(path)
    expected = job['original_fingerprint']
    if any(actual[key] != expected[key] for key in ('size', 'sha256')):
        raise ValueError('已下载原件发生变化，保留原件与知识稿。')
    return path


def verify_archived_original(root, file, job, inventory_cache=None):
    recorded = job['original_archive']
    known_roots = (job['root'],) if isinstance(job.get('root'), str) else ()
    recorded_path = _resolve_archived_path(
        root,
        recorded.get('local_path'),
        expected_relative=recorded.get('local_relative'),
        known_roots=known_roots,
    )
    path = recorded_path
    if file.local_path:
        current_path = local_original(root, file, known_roots=known_roots)
        if current_path != recorded_path:
            if recorded_path.exists() or recorded_path.is_symlink():
                raise ValueError('本地归档身份变化。')
            path = current_path
    info = path.lstat()
    expected = (job.get('temporary_fingerprint') or {}).get('size')
    signature = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
                 expected, recorded['sha256'])
    if not stat.S_ISREG(info.st_mode) or info.st_size != expected:
        raise ValueError('本地归档大小或类型变化。')
    stable = (inventory_cache is not None and os.name != 'nt'
              and time.time_ns() - max(info.st_mtime_ns, info.st_ctime_ns) >= 50_000_000)
    if stable and inventory_cache.get(path) == signature:
        return
    if file_fingerprint(path)['sha256'] != recorded['sha256']:
        raise ValueError('本地归档内容变化。')
    after = path.lstat()
    if (not os.path.samestat(info, after) or info.st_mtime_ns != after.st_mtime_ns
            or info.st_ctime_ns != after.st_ctime_ns or after.st_size != expected):
        raise ValueError('本地归档在校验期间发生变化。')
    if stable:
        if len(inventory_cache) >= 4096 and path not in inventory_cache:
            del inventory_cache[next(iter(inventory_cache))]
        inventory_cache[path] = signature


def ready_records(engine, root: Path) -> list[dict]:
    if not callable(getattr(engine, 'connect', None)):
        return []
    root = Path(root)
    with Session(engine) as session:
        files = {f.source_id: (f, c) for f, c in session.execute(
            select(CourseFile, Course).join(Course).where(CourseFile.is_active.is_(True)))}
        jobs = _jobs(session, root)
        result = []
        for job in jobs.values():
            pair = files.get(job.get('source_id'))
            if not pair or job.get('state') not in {'md_ready', 'complete', 'retained'} or job.get('version') != version_of(pair[0]):
                continue
            try:
                verify_md(root, job)
                if job.get('originally_downloaded') is True:
                    verify_local_original(root, pair[0], job)
                elif job.get('original_archive', {}).get('local_path'):
                    verify_archived_original(root, pair[0], job)
            except (ValueError, OSError, KeyError, TypeError, UnicodeError):
                continue
            term, label = term_identity(pair[1].raw_data or {}, pair[1].term_name)
            result.append(dict(job, course_id=pair[1].source_id, course_name=pair[1].name,
                term_id=term, term_name=label, course_file_source_id=pair[0].source_id))
        return result


def validate_current_term_bootstrap(engine, archive_root: Path) -> bool:
    """只读验明基础 MD 的目录所有权，供首次课件索引创建前检查。"""
    try:
        root = Path(archive_root)
        target = safe_path(root, 'Knowledge Markdown')
        if not target.is_dir() or target.is_symlink():
            return False
        ready = ready_records(engine, root)
        if not ready:
            return False
        with Session(engine) as session:
            jobs = _jobs(session, root)
        allowed_files, allowed_dirs = {}, {target}

        def register(path, expected):
            path = safe_path(root, path.relative_to(root).as_posix())
            if not path.is_relative_to(target):
                raise ValueError('基础 MD 不属于知识目录。')
            previous = allowed_files.get(path)
            if previous and any(previous[key] != expected[key] for key in ('size', 'sha256')):
                raise ValueError('基础 MD 登记冲突。')
            allowed_files[path] = expected
            allowed_dirs.update(parent for parent in path.parents if parent.is_relative_to(target))

        def read_receipt(path):
            # 收据只含固定来源标识和哈希；拒绝链接、超大对象与非普通文件。
            descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
                                 | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
            try:
                stream = os.fdopen(descriptor, 'rb')
            except BaseException:
                os.close(descriptor)
                raise
            with stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
                    raise ValueError('基础 MD 收据不可读。')
                payload = stream.read(4097)
            if len(payload) > 4096:
                raise ValueError('基础 MD 收据超过上限。')
            value = json.loads(payload)
            register(path, dict(size=len(payload), sha256=hashlib.sha256(payload).hexdigest()))
            return value

        for job in jobs.values():
            if job.get('state') not in {'complete', 'retained', 'archived_only'}:
                continue  # 未完成残留不会进入白名单，扫描时保留并拒绝。
            expected_key = hashlib.sha256((str(root)+'\0'+job['source_id']+'\0'+job['version']).encode()).hexdigest()
            origin_key = (hashlib.sha256((str(job['root'])+'\0'+job['source_id']+'\0'+job['version']).encode()).hexdigest()
                          if isinstance(job.get('root'), str) else None)
            if job['key'] not in {expected_key, origin_key} or type(job.get('originally_downloaded')) is not bool:
                return False
            if job['state'] != 'archived_only':
                md = verify_md(root, job, full=True)
                document_root = safe_path(root, f'{OUTPUT}/Documents/{job["key"]}')
                if (md.name != 'document.md' or md.parent.parent != document_root
                        or len(md.parent.name) != 32 or any(char not in '0123456789abcdef' for char in md.parent.name)):
                    return False
                register(md, job['md_fingerprint'])
                for relative, fingerprint in job.get('assets', {}).items():
                    asset = safe_path(root, relative)
                    if not asset.is_relative_to(md.parent / 'assets'):
                        return False
                    register(asset, fingerprint)
            elif job.get('local_archive_revision') != 1 or not job.get('original_archive', {}).get('local_path'):
                return False
            if job['originally_downloaded']:
                if not job.get('cache') and not job.get('temporary_path'):
                    continue
                # 转为使用归档原件后，旧缓存仍须通过下方完整的所有权与文件校验。
                if job.get('local_resume_revision') != 1:
                    return False
                if any(job['original_fingerprint'][key] != job['temporary_fingerprint'][key]
                       for key in ('size', 'sha256')):
                    return False
            token = job['token']
            if (type(token) is not str or len(token) != 32
                    or any(char not in '0123456789abcdef' for char in token)):
                return False
            cache_relative = f'{OUTPUT}/.cache/{job["key"]}/{token}'
            if job.get('cache') != cache_relative or job.get('temporary_path') != cache_relative+'/source.bin':
                return False
            cache = safe_path(root, cache_relative)
            if read_receipt(safe_path(cache, 'owner.json')) != dict(key=job['key'], token=token):
                return False
            receipt = read_receipt(safe_path(cache, 'download.json'))
            fingerprint = job['temporary_fingerprint']
            if (receipt.get('source_id') != job['source_id']
                    or any(receipt.get(key) != fingerprint[key] for key in ('size', 'sha256'))):
                return False
            original = safe_path(root, job['temporary_path'])
            if original.exists():
                register(original, fingerprint)
            elif job['state'] == 'retained':
                return False

        # 跨进程锁是已知脚手架；不接受其它系统目录内容。
        lock = safe_path(root, 'Knowledge Markdown/99_System/Document-Compiler.lock')
        if lock.exists():
            register(lock, dict(size=1, sha256=hashlib.sha256(b'0').hexdigest()))
        scanned, seen = 0, set()
        def scan_error(error):
            raise error
        for folder, directories, files in os.walk(target, followlinks=False, onerror=scan_error):
            scanned += 1 + len(directories) + len(files)
            if scanned > 50000:
                return False
            for name in directories:
                directory = Path(folder) / name
                if directory.is_symlink() or directory not in allowed_dirs:
                    return False
            for name in files:
                path = Path(folder) / name
                if path.is_symlink() or path not in allowed_files:
                    return False
                actual = file_fingerprint(path)
                if any(actual[key] != allowed_files[path][key] for key in ('size', 'sha256')):
                    return False
                seen.add(path)
        return seen == set(allowed_files)
    except Exception:
        # 不删残留，不把不完整/损坏的登记视为目录所有权证明。
        return False


class CurrentTermMarkdown:
    def __init__(self, engine, settings, downloader, *, converter=None, interval=300, sync_lock=None,
                 recording_root=None, cloud=None, cloud_downloader=None, on_ready=None):
        self.recording_root, self.cloud, self.on_ready = recording_root, cloud, on_ready
        self.cloud_downloader = cloud_downloader
        self._active_options = None
        self.engine, self.settings, self.downloader = engine, settings, downloader

        self.converter, self.interval, self.sync_lock = converter, interval, sync_lock
        self._stop, self._wake = threading.Event(), threading.Event()
        self._cloud_credentials_changed = threading.Event()
        self._lock, self._thread = threading.Lock(), None
        self._active_root = None
        self._active_known_roots = ()
        self._inventory_fingerprints = {}  # 只存元数据和已验证摘要，不保留正文。
        self._retained_caches: tuple[Path, ...] = ()
        self._status = dict(status='idle', total=0, existing=0, completed=0, pending=0, failed=0, unsupported=0,
                            issues=[], material_states=[], material_states_total=0)

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name='current-term-md', daemon=True)
            self._thread.start()

    def notify(self, *, cloud_credentials_changed=False):
        if cloud_credentials_changed:
            self._cloud_credentials_changed.set()
        self._wake.set()

    def close(self):
        self._stop.set()
        self._wake.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join()

    def status(self):
        settings = self.settings()
        return dict(self._status, enabled=settings.current_term_md_enabled,
                    scope=getattr(settings, 'material_scope', 'current_term'),
                    original_policy=getattr(settings, 'original_policy', 'knowledge'))

    def _options(self):
        settings = self.settings()
        return (getattr(settings, 'material_scope', 'current_term'), getattr(settings, 'original_policy', 'knowledge'),
                tuple(getattr(settings, 'canvas_skipped_course_ids', ())))

    def _cancelled(self):
        settings = self.settings()
        return self._stop.is_set() or not settings.current_term_md_enabled or (
            self._active_options is not None and self._options() != self._active_options) or (
            self._active_root is not None and str(self._active_root) != settings.archive_root)

    def _run(self):
        while not self._stop.is_set():
            self._wake.clear()
            try:
                self.run_once()
            except Exception:
                self._status = dict(self._status, status='blocked', issues=['后台队列暂不可用，等待下次扫描。'])
            # No periodic full scans while idle. Only deferred work has a deadline.
            delay = self.interval if self._status['status'] == 'blocked' else None
            if self._status.get('next_retry'):
                deadline = max(1, self._status['next_retry'] - time.time())
                delay = min(delay, deadline) if delay else deadline
            self._wake.wait(delay)

    def _save(self, root, job):
        now = datetime.now(timezone.utc)
        with Session(self.engine) as session, session.begin():
            state = session.scalar(select(SyncState).where(SyncState.source == SOURCE, SyncState.resource == job['key']))
            if state is None:
                state = SyncState(source=SOURCE, resource=job['key'])
                session.add(state)
            elif state.cursor:
                previous = json.loads(state.cursor)
                if previous.get('schema') != 1 or previous.get('key') != job['key']:
                    raise ValueError('既有队列记录异常，保留并停止。')
            state.cursor = json.dumps(job, ensure_ascii=False)
            state.status = 'success' if job['state'] == 'complete' else 'idle'
            state.last_sync_at = now
            state.last_error = job.get('error')
            if (job['state'] == 'complete' or job.get('local_archive_revision')) and job.get('original_archive'):
                receipt = job['original_archive']
                row = session.scalar(select(CourseFile).where(CourseFile.source_id == job['source_id']))
                known_roots = self._known_roots(job)
                if (row and row.is_active and not row.hidden and version_of(row) == job['version']
                        and (not job.get('remote_identity') or cloud_identity(row) == job['remote_identity'])
                        and not self._existing(row, root, check_disk=bool(job.get('local_archive_revision')), known_roots=known_roots)):
                    size = job['temporary_fingerprint']['size']
                    if receipt.get('cloud_path'):
                        row.cloud_path, row.cloud_size, row.cloud_backed_up_at = receipt['cloud_path'], size, now
                    elif receipt.get('local_path'):
                        resolved = _resolve_archived_path(
                            root,
                            receipt['local_path'],
                            expected_relative=receipt.get('local_relative'),
                            known_roots=known_roots,
                        )
                        row.local_path, row.download_status = str(resolved), 'downloaded'
                        row.download_sha256, row.downloaded_size = receipt['sha256'], size
                        row.downloaded_at, row.downloaded_source_updated_at = now, row.source_updated_at
        if job['state'] == 'complete' and self.on_ready:
            try:
                self.on_ready()
            except Exception:
                pass  # A downstream notification cannot undo a committed publication.

    def _flush_discovered(self, batch):
        """只合并无副作用的首次格式登记；不覆盖并行发布的任何检查点。"""
        if not batch:
            return
        dialect = self.engine.dialect.name
        if dialect == 'sqlite':
            from sqlalchemy.dialects.sqlite import insert
        elif dialect == 'postgresql':
            from sqlalchemy.dialects.postgresql import insert
        else:
            raise ValueError('不支持批量登记的数据库。')
        now = datetime.now(timezone.utc)
        values = [dict(source=SOURCE, resource=j['key'], cursor=json.dumps(j, ensure_ascii=False),
                       status='idle', last_sync_at=now) for j in batch]
        statement = insert(SyncState).on_conflict_do_nothing(index_elements=['source', 'resource'])
        with self.engine.begin() as connection:
            connection.execute(statement, values)
        batch.clear()

    def _persist_scan(self, root, summary):
        current = dict(summary, root=str(root))
        with Session(self.engine) as session:
            state = session.scalar(select(SyncState).where(SyncState.source == SOURCE, SyncState.resource == 'scan'))
            if state is not None and state.status == 'success' and state.cursor:
                try:
                    previous = json.loads(state.cursor)
                    # Only a changed semantic result is durable progress; the
                    # latest liveness timestamp remains available in memory.
                    previous.pop('scanned_at', None)
                    if previous == {k:v for k,v in current.items() if k != 'scanned_at'}:
                        return
                except (AttributeError, KeyError, ValueError, TypeError):
                    pass
            if state is None:
                state = SyncState(source=SOURCE, resource='scan')
                session.add(state)
            state.cursor = json.dumps(current, ensure_ascii=False)
            state.status = 'success'
            state.last_sync_at = datetime.now(timezone.utc)
            session.commit()

    def _snapshot(self, root):
        with Session(self.engine) as session:
            ids = selected_ids(session, self._options()[0])
            skipped = getattr(self.settings(), 'canvas_skipped_course_ids', ())
            if skipped:
                ids -= set(session.scalars(select(Course.id).where(Course.source_id.in_(skipped))))
            rows = list(session.scalars(select(CourseFile).options(load_only(
                CourseFile.id, CourseFile.source_id, CourseFile.course_id, CourseFile.source_updated_at,
                CourseFile.size, CourseFile.display_name, CourseFile.filename, CourseFile.local_path,
                CourseFile.download_status, CourseFile.downloaded_size, CourseFile.download_sha256,
                CourseFile.downloaded_source_updated_at, CourseFile.cloud_size, CourseFile.cloud_path,
                CourseFile.cloud_backed_up_at, CourseFile.hidden, CourseFile.is_active,
            )).where(CourseFile.is_active.is_(True), CourseFile.hidden.is_(False),
                     CourseFile.course_id.in_(ids)).order_by(CourseFile.id)))
            for row in rows:
                session.expunge(row)
            jobs = _jobs(session, root)
            scan = session.scalar(select(SyncState).where(SyncState.source == SOURCE, SyncState.resource == 'scan'))
            known = []
            if scan and scan.cursor:
                try:
                    scan_data = json.loads(scan.cursor)
                    if isinstance(scan_data, dict) and isinstance(scan_data.get('root'), str):
                        known.append(scan_data['root'])
                except (ValueError, TypeError, RecursionError):
                    pass
            for job in jobs.values():
                if isinstance(job.get('root'), str):
                    known.append(job['root'])
            self._active_known_roots = tuple(dict.fromkeys(known))
            return rows, jobs

    def _known_roots(self, job=None):
        roots = list(self._active_known_roots)
        if isinstance(job, dict) and isinstance(job.get('root'), str):
            roots.append(job['root'])
        return tuple(dict.fromkeys(roots))

    @staticmethod
    def _existing(file, root, *, check_disk=False, known_roots=()):
        if file.local_path:
            try:
                path = _resolve_archived_path(root, file.local_path, known_roots=known_roots)
                if path.exists() or path.is_symlink():
                    return True
                # If local_path re-anchored from another root and does not exist on disk,
                # do not treat the missing migrated file as locally present.
                raw = Path(file.local_path)
                if raw.is_absolute() and not raw.is_relative_to(root):
                    return False
                if file.download_status == 'downloaded' and not check_disk:
                    return True
                return False
            except ValueError:
                if file.download_status == 'downloaded' and not check_disk:
                    return True
                return False
        if file.download_status == 'downloaded' and not check_disk:
            return True
        return False

    @staticmethod
    def _local_foundation_candidate(file):
        # PPT/PDF 保留既有强审校队列；仅补齐它没有接收的本地文档与文本。
        from .course_inventory import AUTO_COURSE_SUFFIXES
        from .current_term_md_conversion import DOCUMENT_EXTENSIONS, TEXT_SUFFIXES
        name = file.display_name or file.filename or file.local_path or ''
        suffix = Path(name).suffix.casefold()
        large_slides = suffix == '.pptx' and 100 * 1024**2 < (file.downloaded_size or file.size or 0) <= MAX_FILE_BYTES
        return (file.download_status == 'downloaded' and bool(file.local_path)
                and (large_slides or suffix in (DOCUMENT_EXTENSIONS | TEXT_SUFFIXES) - AUTO_COURSE_SUFFIXES))

    @staticmethod
    def _supported_source(file):
        from .current_term_md_conversion import DOCUMENT_EXTENSIONS, TEXT_SUFFIXES
        name = file.display_name or file.filename or file.local_path or ''
        return Path(name).suffix.casefold() in DOCUMENT_EXTENSIONS | TEXT_SUFFIXES

    @staticmethod
    def _resume_text_conversion(root, file, job):
        """仅唤醒本次新增格式的旧本地转换失败，不重新下载或泛化重试。"""
        suffix = Path(file.display_name or file.filename or '').suffix.casefold()
        error_types = {'.html': 'DocumentTextError', '.htm': 'DocumentTextError', '.ipynb': 'ValueError'}
        if (job.get('state') != 'failed' or job.get('attempts', 0) < 3
                or job.get('originally_downloaded') is not False or job.get('md_path')
                or job.get('conversion_revision') == CONVERSION_REVISION
                or suffix not in error_types or job.get('error_type') != error_types[suffix]
                or not job.get('temporary_path') or not job.get('temporary_fingerprint')):
            return False
        try:
            source = safe_path(root, job['temporary_path'])
            cache = safe_path(root, job['cache'])
            return (source.parent == cache and source.name == 'source.bin'
                    and file_fingerprint(source) == job['temporary_fingerprint'])
        except (ValueError, OSError, KeyError, TypeError):
            return False

    def run_once(self):
        if self._cancelled():
            self._status = dict(self._status, status='disabled', next_retry=None)
            return self.status()
        if not self._lock.acquire(blocking=False):
            return self.status()
        sync_acquired = False
        summary = None
        try:
            if self.sync_lock is not None:
                sync_acquired = self.sync_lock.acquire(blocking=False)
                if not sync_acquired:
                    self._status = dict(self._status, status='blocked', issues=['等待课程同步结束。'])
                    return self.status()
            root = Path(self.settings().archive_root)
            self._active_root = root
            self._active_options = self._options()
            safe_path(root)
            rows, jobs = self._snapshot(root)
            by_identity = {(j.get('source_id'), j.get('version')): j for j in jobs.values()
                           if j.get('source_id') and j.get('version')}
            credentials_changed = self._cloud_credentials_changed.is_set()
            if credentials_changed:
                self._cloud_credentials_changed.clear()
            retained = []
            for previous in jobs.values():
                paths = list(previous.get('superseded_caches') or [])
                if previous.get('state') == 'failed' and previous.get('cache'):
                    paths.append(previous['cache'])
                for relative in paths:
                    try:
                        retained.append(safe_path(root, relative))
                    except (ValueError, TypeError):
                        continue
            self._retained_caches = tuple(retained)
            prior_material_states = list(self._status.get('material_states') or [])
            summary = dict(status='running', total=len(rows), existing=0, completed=0, pending=0, failed=0,
                unsupported=0, issues=[], material_states=prior_material_states,
                material_states_total=len(rows),
                scanned_at=datetime.now(timezone.utc).isoformat())
            cloud_auth_blocked = False
            discovered = []
            observations = {}
            for file in rows:
                if self._cancelled():
                    break
                version = version_of(file)
                key = hashlib.sha256((str(root) + '\0' + file.source_id + '\0' + version).encode()).hexdigest()
                job = jobs.get(key) or by_identity.get((file.source_id, version))
                if job is not None:
                    key = job['key']
                local_policy = self._active_options[1] == 'local'
                missing_original = not self._existing(file, root, check_disk=local_policy,
                                                      known_roots=self._active_known_roots)
                local_transfer = local_policy and (missing_original or bool(job and job.get('local_archive_revision')))
                local_foundation = self._local_foundation_candidate(file) and not missing_original
                if job and job.get('state') == 'archived_only' and self._converter_wake(root, file, job):
                    job.update(state='original_ready', conversion_revision=CONVERSION_REVISION)
                    self._save(root, job)  # Consume the new revision before retrying conversion.
                if not missing_original and not job and not local_foundation:
                    summary['existing'] += 1
                    continue
                if local_transfer and (not job or missing_original or job['state'] not in {'complete', 'archived_only'}):
                    if not job:
                        job = dict(schema=1, root=str(root), key=key, version=version,
                                   source_id=file.source_id, name=file.display_name or file.filename or '文件',
                                   originally_downloaded=False, state='pending', attempts=0)
                    jobs[key] = job
                    if job.get('local_archive_revision') != 1 and (missing_original or job.get('original_archive')):
                        job.update(local_archive_revision=1, originally_downloaded=False, transfer_attempts=0)
                    identity = cloud_identity(file)
                    wait = job.get('transfer_error')
                    identity_changed = (job.get('failed_source_identity') != identity
                                        or ('failed_source_hash' in job and job['failed_source_hash'] != file.download_sha256))
                    if ((wait == 'auth_required' and credentials_changed)
                            or (wait in {'cloud_not_found', 'cloud_integrity'} and identity_changed)):
                        job.update(transfer_attempts=0, retry_after=0)
                        job.pop('transfer_error', None)
                    if job.get('transfer_error') in {'auth_required', 'cloud_not_found', 'cloud_integrity', 'transfer_failed', 'too_large'}:
                        summary['failed'] += 1
                        self._count_transfer_failure(summary, job['transfer_error'], job.get('error'))
                        continue
                    if (job.get('state') == 'failed' and (job.get('transfer_attempts', 0) >= 3
                            or (job.get('transfer_attempts') and job.get('retry_after', 0) > time.time()))):
                        summary['failed'] += 1
                        if job.get('transfer_error'):
                            self._count_transfer_failure(summary, job['transfer_error'], job.get('error'))
                        if job.get('retry_after'):
                            summary['next_retry'] = min(summary.get('next_retry', float('inf')), job['retry_after'])
                        continue
                    try:
                        self._status = dict(summary, current_file=job['name'])
                        with pause_on_disk_pressure():
                            self._archive_local_first(root, file, job, cloud_auth_blocked=cloud_auth_blocked)
                    except StoragePaused as exc:
                        summary.update(status='blocked')
                        observations[key] = dict(md_status='blocked', failure_code='storage_paused')
                        self._count_transfer_failure(summary, 'storage_paused', str(exc))
                        if not exc.file_specific:
                            break
                        continue
                    except InterruptedError:
                        summary['pending'] += 1
                        break
                    except Exception as exc:
                        code, message = transfer_failure(exc)
                        cloud_auth_blocked = cloud_auth_blocked or code == 'auth_required'
                        attempts = 3 if code == 'too_large' else job.get('transfer_attempts', 0) + 1
                        job.update(state='failed', error=message, error_type=type(exc).__name__, transfer_error=code,
                                   transfer_attempts=attempts, failed_source_identity=identity,
                                   failed_source_hash=file.download_sha256)
                        if code == 'network_error' and job['transfer_attempts'] < 3:
                            job['retry_after'] = time.time() + 3600
                            summary['next_retry'] = min(summary.get('next_retry', float('inf')), job['retry_after'])
                        else:
                            job.pop('retry_after', None)
                        self._save(root, job)
                        summary['failed'] += 1
                        self._count_transfer_failure(summary, code, message)
                        continue
                if (job and job.get('state') == 'original_ready' and job.get('local_archive_revision')
                        and job.get('original_archive', {}).get('local_path')):
                    try:
                        verify_archived_original(root, file, job, self._inventory_fingerprints)
                    except (OSError, ValueError, KeyError, TypeError):
                        observations[key] = dict(original_status='unverified', md_status='unverified',
                                                 failure_code='verification_failed')
                        summary['failed'] += 1
                        continue
                    known_roots = self._known_roots(job)
                    recorded = job['original_archive']
                    destination = _resolve_archived_path(
                        root,
                        recorded.get('local_path'),
                        expected_relative=recorded.get('local_relative'),
                        known_roots=known_roots,
                    )
                    if file.local_path and not destination.exists():
                        destination = local_original(root, file, known_roots=known_roots)
                    self._status = dict(summary, current_file=job['name'])
                    try:
                        with pause_on_disk_pressure():
                            self._convert_archived_original(root, file, job, destination)
                        if job['state'] == 'complete':
                            summary['completed'] += 1
                        else:
                            summary['original_only'] = summary.get('original_only', 0) + 1
                            summary['unsupported' if job.get('conversion_status') == 'unsupported' else 'failed'] += 1
                    except StoragePaused as exc:
                        summary.update(status='blocked')
                        observations[key] = dict(md_status='blocked', failure_code='storage_paused')
                        self._count_transfer_failure(summary, 'storage_paused', str(exc))
                        if not exc.file_specific:
                            break
                    except InterruptedError:
                        summary['pending'] += 1
                        break
                    continue
                if job and job['state'] == 'archived_only':
                    try:
                        verify_archived_original(root, file, job, self._inventory_fingerprints)
                    except (OSError, ValueError, KeyError, TypeError):
                        observations[key] = dict(original_status='unverified', md_status='unverified', failure_code='verification_failed')
                        summary['failed'] += 1
                        continue
                    summary['original_only'] = summary.get('original_only', 0) + 1
                    summary['unsupported' if job.get('conversion_status') == 'unsupported' else 'failed'] += 1
                    continue
                if job and job['state'] in {'complete', 'retained'}:
                    try:
                        verify_md(root, job, inventory_cache=self._inventory_fingerprints)
                    except (ValueError, OSError, KeyError, TypeError):
                        observations[key] = dict(md_status='unverified', failure_code='verification_failed')
                    try:
                        if job.get('originally_downloaded') is True:
                            self._fresh_local_original(root, file, job)
                        elif job.get('original_archive', {}).get('local_path'):
                            verify_archived_original(root, file, job, self._inventory_fingerprints)
                    except (ValueError, OSError, KeyError, TypeError):
                        observations.setdefault(key, {}).update(original_status='unverified', md_status='unverified',
                                                                failure_code='verification_failed')
                    if key in observations:
                        summary['failed'] += 1
                        summary['issues'].append('已有 MD 或其来源校验失败，保留记录和原件，请检查。')
                    else:
                        summary['completed'] += 1
                    continue
                newly_discovered = job is None
                if not job:
                    job = dict(schema=1, root=str(root), key=key, version=version,
                        source_id=file.source_id, name=file.display_name or file.filename or (
                            Path(file.local_path).name if local_foundation else '文件'),
                        originally_downloaded=local_foundation, state='pending', attempts=0)
                jobs[key] = job
                if not self._supported_source(file):
                    reason = '此格式暂不支持完整转 MD；原件及已下载缓存保留，不再自动下载。'
                    if job.get('state') != 'unsupported' or job.get('unsupported_reason') != reason:
                        job.update(state='unsupported', unsupported_reason=reason)
                        if newly_discovered and self.engine.dialect.name in {'sqlite', 'postgresql'}:
                            discovered.append(job)
                            if len(discovered) >= 64:
                                self._flush_discovered(discovered)
                        else:
                            self._save(root, job)
                    summary['unsupported'] += 1
                    if reason not in summary['issues']:
                        summary['issues'].append(reason)
                    continue
                # 旧临时任务失败后，若正式归档已接管同一原件，改走只读本地转换。
                # 要求当时的下载摘要与当前本机原件完全相同，保留旧缓存、次数和所有权记录。
                resume_local = False
                if (local_foundation and job.get('state') == 'failed' and not job.get('md_path')
                        and not job.get('local_resume_revision')
                        and (Path(job['name']).suffix.lower(), job.get('error_type')) in
                        {('.xlsx', 'DocumentTextError'), ('.ipynb', 'ValueError')}):
                    try:
                        actual = file_fingerprint(local_original(root, file, known_roots=self._active_known_roots))
                        expected = job.get('original_fingerprint') or job.get('temporary_fingerprint') or {}
                        resume_local = all(actual[k] == expected.get(k) for k in ('size', 'sha256'))
                    except (OSError, ValueError, TypeError, AttributeError):
                        pass
                    if resume_local:
                        job.update(originally_downloaded=True, local_resume_revision=1,
                                   original_fingerprint=actual,
                                   original_path=local_original(root, file, known_roots=self._active_known_roots).relative_to(root).as_posix())
                        self._save(root, job)
                resume_text = (resume_local or self._converter_wake(root, file, job)
                               or (not local_foundation and self._resume_text_conversion(root, file, job)))
                if job.get('state') == 'failed' and job.get('failure_code') == 'auth_required' and credentials_changed:
                    job.update(state='pending')
                    job.pop('failure_code', None)
                    job.pop('retry_after', None)
                    self._save(root, job)
                if job.get('state') == 'failed' and not resume_text and job.get('failure_code') != 'network_error':
                    # Unknown historic failures have no trustworthy dependency receipt.
                    # The two verified legacy migrations above remain the only exceptions.
                    summary['failed'] += 1
                    continue
                if job.get('state') == 'failed' and not resume_text and (
                        job.get('attempts', 0) >= 3 or time.time() < job.get('retry_after', 0)):
                    summary['failed'] += 1
                    if job.get('attempts', 0) < 3:
                        summary['next_retry'] = min(summary.get('next_retry', float('inf')), job['retry_after'])
                    continue
                if resume_text:
                    # 先登记本次确定性续转，崩溃或失败也不能反复唤醒同一旧任务。
                    job.update(conversion_revision=CONVERSION_REVISION, state='pending')
                    self._save(root, job)
                if low_power():
                    summary.update(status='blocked', issues=['低电量模式下暂停批量拉取。'])
                    break
                self._status = dict(summary, current_file=job['name'])
                prior_failure_code = job.pop('failure_code', None)
                try:
                    with pause_on_disk_pressure():
                        if job.get('originally_downloaded') is True:
                            self._process_local(root, file, job)
                        else:
                            self._process(root, file, job)
                    summary['completed'] += 1
                except StoragePaused as exc:
                    if prior_failure_code is not None and 'failure_code' not in job:
                        job['failure_code'] = prior_failure_code
                    summary.update(status='blocked')
                    observations[key] = dict(md_status='blocked', failure_code='storage_paused')
                    self._count_transfer_failure(summary, 'storage_paused', str(exc))
                    if not exc.file_specific:
                        break
                    continue
                except InterruptedError:
                    if prior_failure_code is not None and 'failure_code' not in job:
                        job['failure_code'] = prior_failure_code
                    summary['pending'] += 1
                    break
                except Exception as exc:
                    # 不把下载 URL、正文、凭据或异常路径写进状态。
                    job.update(state='failed', attempts=job['attempts'] + 1,
                        error='转换或校验未完成，原件与既有知识稿保留。', error_type=type(exc).__name__)
                    if isinstance(exc, CloudAuthError):
                        job['failure_code'] = 'auth_required'
                    elif isinstance(exc, ArchiveSizeExceeded):
                        job['failure_code'] = 'too_large'
                    elif _is_network_error(exc):
                        job['failure_code'] = 'network_error'
                    elif job.get('md_path') or job.get('temporary_fingerprint') or job.get('original_fingerprint'):
                        job.setdefault('failure_code', 'verification_failed')
                    else:
                        job.setdefault('failure_code', 'transfer_failed')
                    if job['failure_code'] == 'network_error' and job['attempts'] < 3:
                        job['retry_after'] = time.time() + 3600
                    else:
                        job.pop('retry_after', None)
                    self._save(root, job)
                    if job.get('cache'):
                        try:
                            self._retained_caches = (*self._retained_caches, safe_path(root, job['cache']))
                        except (ValueError, TypeError):
                            pass
                    summary['failed'] += 1
                    if job.get('md_path') and self._active_options[1] == 'cloud':
                        summary['issues'] = ['云盘转存或校验未完成，原件已保留。']
                    if job['attempts'] < 3 and job.get('retry_after'):
                        summary['next_retry'] = min(summary.get('next_retry', float('inf')), job['retry_after'])
            if summary['status'] != 'blocked':
                summary['status'] = 'idle' if not self._cancelled() else 'paused'
            summary['current_file'] = None
            summary['pending'] = max(summary['pending'], summary['total']-summary['existing']-summary['completed']
                -summary['failed']-summary['unsupported'])
            # Material views are computed from this scan's committed work and bounded
            # independently of inventory size. Put actionable rows before ordinary ones.
            issues, ordinary = [], []
            for file in rows:
                version = version_of(file)
                key = hashlib.sha256((str(root) + '\0' + file.source_id + '\0' + version).encode()).hexdigest()
                job = jobs.get(key) or by_identity.get((file.source_id, version))
                if job is not None:
                    key = job['key']
                view = _material_state(root, key, file, job, observations.get(key),
                                       known_roots=self._active_known_roots)
                group = issues if view['failure_code'] else ordinary
                if len(group) < _MATERIAL_LIMIT:
                    group.append(view)
            summary.update(material_states=(issues + ordinary)[:_MATERIAL_LIMIT], material_states_total=len(rows))
            self._flush_discovered(discovered)
            self._persist_scan(root, summary)
            self._status = summary
            return self.status()
        except Exception as exc:
            # Batch/scan checkpoints also write SQLite, outside the per-file guard.
            # A full volume cannot safely persist another error record. Retain the
            # last committed item receipts and expose the pause in memory instead.
            if not is_disk_pressure(exc):
                raise
            blocked = dict(self._status if summary is None else summary,
                           status='blocked', current_file=None)
            blocked['pending'] = max(blocked['pending'], blocked['total'] - blocked['existing']
                                     - blocked['completed'] - blocked['failed'] - blocked['unsupported'])
            self._count_transfer_failure(blocked, 'storage_paused', '磁盘可用空间不足，队列已暂停；保留原件与已登记的进度。')
            self._status = blocked
            return self.status()
        finally:
            self._active_root = self._active_options = None
            self._active_known_roots = ()
            if sync_acquired:
                self.sync_lock.release()
            self._lock.release()

    @staticmethod
    def _count_transfer_failure(summary, code, message):
        counts = summary.setdefault('transfer_failures', {})
        counts[code] = counts.get(code, 0) + 1
        if message and message not in summary['issues']:
            summary['issues'].append(message)

    def _fresh(self, root, file, *, check_disk=False, remote_identity=None):
        with Session(self.engine) as session:
            fresh = session.get(CourseFile, file.id)
            if fresh is None or not fresh.is_active or fresh.hidden or fresh.course_id not in selected_ids(session, self._options()[0]) or version_of(fresh) != version_of(file):
                raise ValueError('来源版本或学期变化，临时原件保留。')
            if remote_identity is not None and cloud_identity(fresh) != remote_identity:
                raise CloudIntegrityError('云盘登记在归档期间发生变化。')
            return self._existing(fresh, root, check_disk=check_disk, known_roots=self._active_known_roots)

    def _fresh_local_original(self, root, file, job):
        with Session(self.engine) as session:
            fresh = session.get(CourseFile, file.id)
            if (fresh is None or not fresh.is_active or fresh.hidden or fresh.course_id not in selected_ids(session, self._options()[0])
                    or version_of(fresh) != version_of(file) or not self._local_foundation_candidate(fresh)):
                raise ValueError('本地来源版本或学期变化，保留原件与知识稿。')
            if job.get('original_fingerprint'):
                return verify_local_original(root, fresh, job)
            return local_original(root, fresh, known_roots=self._known_roots(job))

    def _converter_wake(self, root, file, job):
        """Spend a changed converter revision once, only against a verified local input."""
        code = job.get('failure_code')
        if (code not in {'content_unreadable', 'unsupported_format'} or job.get('md_path')
                or job.get('conversion_revision') == CONVERSION_REVISION or not self._supported_source(file)):
            return False
        try:
            known_roots = self._known_roots(job)
            if job.get('original_archive', {}).get('local_path'):
                path = local_original(root, file, known_roots=known_roots)
                recorded_path = _resolve_archived_path(
                    root,
                    job['original_archive'].get('local_path'),
                    expected_relative=job['original_archive'].get('local_relative'),
                    known_roots=known_roots,
                )
                if path != recorded_path and (recorded_path.exists() or recorded_path.is_symlink()):
                    return False
                expected = job['temporary_fingerprint']
            elif job.get('originally_downloaded') is True:
                path = local_original(root, file, known_roots=known_roots)
                expected = job['original_fingerprint']
            else:
                path = self._owned_cache(root, job) / 'source.bin'
                if path != safe_path(root, job['temporary_path']):
                    return False
                expected = job['temporary_fingerprint']
            actual = file_fingerprint(path)
            return all(actual[k] == expected[k] for k in ('sha256', 'size'))
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _convert(self, source, job, destination, *, temporary=False, root=None):
        try:
            if self.converter is not None:
                result = self.converter(source, job['name'], destination, self._cancelled)
            else:
                from .current_term_md_conversion import convert_local
                compact = temporary and job.get('original_policy') == 'knowledge'
                result = convert_local(source, job['name'], destination, self._cancelled, text_only=compact)
        except Exception as exc:
            if not isinstance(exc, InterruptedError) and not is_disk_pressure(exc):
                job.update(failure_code=_conversion_failure(exc), conversion_revision=CONVERSION_REVISION)
            raise
        job.pop('failure_code', None)
        sync_directory_chain(destination, root if root is not None else self._active_root)
        return result

    def _process_local(self, root, file, job):
        """已有原件只读转换；不下载、不上传、不进入临时原件清理路径。"""
        source = self._fresh_local_original(root, file, job)
        if not job.get('original_fingerprint'):
            job.update(original_path=source.relative_to(root).as_posix(),
                       original_fingerprint=file_fingerprint(source), state='source_ready')
            self._save(root, job)
        if not job.get('md_path'):
            if self._cancelled():
                raise InterruptedError()
            output = f'{OUTPUT}/Documents/{job["key"]}/{uuid.uuid4().hex}'
            converted = self._convert(source, job, safe_path(root, output), root=root)
            if self._cancelled():
                raise InterruptedError()
            self._fresh_local_original(root, file, job)
            job.update(md_path=output+'/'+converted['md'], md_fingerprint=converted['md_fingerprint'],
                       assets={output+'/'+p: fp for p, fp in converted['assets'].items()},
                       units=converted['units'], state='md_ready')
            verify_md(root, job, full=True)
            self._save(root, job)
        verify_md(root, job, full=True)
        self._fresh_local_original(root, file, job)
        if self._cancelled():
            raise InterruptedError()
        job.update(state='complete', cleaned=False, error=None, attempts=job['attempts'] + 1)
        self._save(root, job)

    def _process(self, root, file, job):
        if job.get('md_path'):
            if job.get('md_source_sha256') and job['md_source_sha256'] != job.get('temporary_fingerprint', {}).get('sha256'):
                raise ValueError('原件与旧知识稿来源不一致，保留两份证据。')
            verify_md(root, job, full=True)
            self._cleanup(root, file, job)
            return
        if self._fresh(root, file):
            raise ValueError('用户已下载原件，停止临时转换。')
        if not job.get('temporary_path'):
            # 下载器先提交收据和固定名字，再返回；进程中断也不重复下载。
            if job.get('cache'):
                recovered = safe_path(root, job['cache']+'/source.bin')
                receipt_path = safe_path(root, job['cache']+'/download.json')
                if recovered.is_file() and receipt_path.is_file():
                    receipt = json.loads(receipt_path.read_text())
                    fingerprint = file_fingerprint(recovered)
                    if receipt.get('source_id') != file.source_id or any(receipt.get(k) != fingerprint[k] for k in ('size', 'sha256')):
                        raise ValueError('已下载临时原件与收据不一致，停止。')
                    sync_directory_chain(recovered.parent, root)
                    job.update(temporary_path=recovered.relative_to(root).as_posix(), temporary_fingerprint=fingerprint, state='downloaded')
                    self._save(root, job)
        if not job.get('temporary_path'):
            with download_window(root, self.recording_root, retained=self._retained_caches):
                self._download(root, file, job)
        source = safe_path(root, job['temporary_path'])
        if file_fingerprint(source) != job['temporary_fingerprint']:
            raise ValueError('临时原件发生变化，停止转换。')
        output = f'{OUTPUT}/Documents/{job["key"]}/{uuid.uuid4().hex}'
        converted = self._convert(source, job, safe_path(root, output), temporary=True, root=root)
        if self._cancelled():
            raise InterruptedError()
        if file_fingerprint(source) != job['temporary_fingerprint']:
            raise ValueError('转换期间原件变化，停止清理。')
        job.update(md_path=output+'/'+converted['md'], md_fingerprint=converted['md_fingerprint'],
            assets={output+'/'+p: fp for p, fp in converted['assets'].items()}, units=converted['units'], state='md_ready')
        verify_md(root, job, full=True)
        self._fresh(root, file)
        self._save(root, job)  # 正文、资源与来源版本确认后持久化，再执行清理。
        self._cleanup(root, file, job)

    @staticmethod
    def _owned_cache(root, job):
        expected = f'{OUTPUT}/.cache/{job["key"]}/{job["token"]}'
        if job['cache'] != expected or job.get('originally_downloaded') is not False:
            raise ValueError('临时原件所有权不匹配。')
        cache = safe_path(root, expected)
        if json.loads(safe_path(cache, 'owner.json').read_text()) != dict(key=job['key'], token=job['token']):
            raise ValueError('临时原件所有权不匹配。')
        return cache

    def _convert_archived_original(self, root, file, job, destination):
        if self._cancelled():
            raise InterruptedError()
        if not self._supported_source(file):
            job.update(state='archived_only', conversion_status='unsupported',
                       failure_code='unsupported_format', conversion_revision=CONVERSION_REVISION)
        else:
            try:
                job.pop('failure_code', None)
                candidate = None
                if not job.get('md_path'):
                    output = f'{OUTPUT}/Documents/{job["key"]}/{uuid.uuid4().hex}'
                    converted = self._convert(destination, job, safe_path(root, output), root=root)
                    candidate = dict(job, md_path=output+'/'+converted['md'], md_fingerprint=converted['md_fingerprint'],
                                     assets={output+'/'+p: fp for p, fp in converted['assets'].items()}, units=converted['units'])
                    verify_md(root, candidate, full=True)
                else:
                    verify_md(root, job, full=True)
                self._fresh(root, file, check_disk=True)
                if self._cancelled():
                    raise InterruptedError()
                if candidate is not None:
                    job.update(candidate)
                job.update(state='complete', conversion_status='complete')
            except InterruptedError:
                raise
            except Exception as exc:
                if is_disk_pressure(exc):
                    raise
                job.update(state='archived_only', conversion_status='failed', error_type=type(exc).__name__,
                           error='原件已归档，但未生成可校验的 Markdown。')
                job.setdefault('failure_code', 'verification_failed')
        self._save(root, job)

    def _archive_local_first(self, root, file, job, *, cloud_auth_blocked=False):
        """本地策略先提交原件收据；转换失败不影响原件可用性。"""
        if self._cancelled():
            raise InterruptedError()
        already_local = self._fresh(root, file, check_disk=True)
        receipt = job.get('original_archive') or {}
        prior_source_hash = (job.get('md_source_sha256') or job.get('temporary_fingerprint', {}).get('sha256')) if job.get('md_path') else None
        known_roots = self._known_roots(job)
        destination = (
            _resolve_archived_path(
                root,
                receipt.get('local_path'),
                expected_relative=receipt.get('local_relative'),
                known_roots=known_roots,
            )
            if (receipt.get('local_path') or receipt.get('local_relative'))
            else None
        )
        if destination is not None and not destination.is_file() and already_local:
            try:
                relocated = local_original(root, file, known_roots=known_roots)
                expected = job.get('temporary_fingerprint') or {}
                if (not destination.is_symlink() and relocated.is_file() and receipt.get('sha256')
                        and expected.get('sha256') == receipt['sha256']
                        and file_fingerprint(relocated) == expected):
                    destination = relocated
                    receipt = dict(receipt, local_path=str(destination),
                                   local_relative=destination.relative_to(root).as_posix())
            except (ValueError, OSError, KeyError, TypeError):
                pass
        if destination is None or not destination.is_file():
            if already_local:
                # 手工下载赢得竞态：绝不替换该记录，也不清理已有缓存。
                raise ValueError('已有其他本地原件，保留全部文件。')
            if job.get('cache') and job.get('remote_identity') and job['remote_identity'] != cloud_identity(file):
                # 登记换了对象：保留旧缓存并记录其目录，不拿旧收据冒充新对象。
                stale = self._owned_cache(root, job)
                if (stale / 'source.bin').is_file():
                    job['superseded_caches'] = [*job.get('superseded_caches', [])[-7:], job['cache']]
                    self._retained_caches = (*self._retained_caches, stale)
                for field in ('cache', 'token', 'temporary_path', 'remote_identity'):
                    job.pop(field, None)
            if job.get('cache'):
                cache = self._owned_cache(root, job)
                source = safe_path(cache, 'source.bin')
                if not source.is_file():
                    job.pop('temporary_path', None)
                elif not job.get('temporary_path'):
                    fingerprint = file_fingerprint(source)
                    recovery = json.loads(safe_path(cache, 'download.json').read_text())
                    if recovery.get('source_id') != file.source_id or any(
                            recovery.get(k) != fingerprint[k] for k in ('size', 'sha256')):
                        raise ValueError('已下载临时原件与收据不一致。')
                    sync_directory_chain(cache, root)
                    job.update(temporary_path=source.relative_to(root).as_posix(), temporary_fingerprint=fingerprint)
            if not job.get('temporary_path'):
                if cloud_auth_blocked and cloud_source(file):
                    raise CloudAuthError('交大云盘需要重新授权。')
                if prior_source_hash:
                    # 新下载会更新临时指纹；单独保留旧稿来源，避免重启后混用。
                    job.setdefault('md_source_sha256', prior_source_hash)
                with download_window(root, self.recording_root, retained=self._retained_caches):
                    self._download(root, file, job)
            cache = self._owned_cache(root, job)
            source = safe_path(cache, 'source.bin')
            expected = job['temporary_fingerprint']
            if source.relative_to(root).as_posix() != job['temporary_path'] or file_fingerprint(source) != expected:
                raise ValueError('临时原件指纹变化。')
            if prior_source_hash and prior_source_hash != expected['sha256']:
                raise ValueError('重新下载的原件与旧知识稿来源不一致，保留两份证据。')
            if self._cancelled() or self._fresh(root, file, check_disk=True, remote_identity=job.get('remote_identity')):
                raise InterruptedError()
            if job.get('remote_identity') and file.download_sha256 and file.download_sha256.lower() != expected['sha256']:
                raise CloudIntegrityError('云盘原件与当前登记哈希不一致。')
            receipt = place_original(source, root, job['name'], expected['sha256'], 'local', None)
            destination = Path(receipt['local_path'])
        expected = job['temporary_fingerprint']
        actual = file_fingerprint(destination)
        if any(actual[k] != expected[k] for k in ('sha256', 'size')):
            raise ValueError('本地归档原件已修改，不覆盖。')
        self._fresh(root, file, check_disk=True)
        if self._cancelled():
            raise InterruptedError()
        job.update(state='original_ready', original_archive=receipt, original_policy='local', error=None)
        job.pop('retry_after', None)
        self._save(root, job)
        if job.get('temporary_path'):
            source = safe_path(self._owned_cache(root, job), 'source.bin')
            if source.exists() and not self._cancelled() and source.stat().st_nlink == 1 and (
                    source.relative_to(root).as_posix() == job['temporary_path'] and file_fingerprint(source) == expected):
                source.unlink()  # 原件已独立保存、验证并登记；不依赖转换成功。
            job['cleaned'] = not source.exists()
        if self._cancelled():
            raise InterruptedError()
        self._convert_archived_original(root, file, job, destination)

    def _download(self, root, file, job):
        if self._cancelled():
            raise InterruptedError()
        use_cloud = self._active_options[1] == 'local' and cloud_source(file)
        expected_size = file.cloud_size if use_cloud else file.size
        if expected_size is not None and expected_size > MAX_FILE_BYTES:
            raise ArchiveSizeExceeded('文件超过 500 MiB 安全上限。')
        if expected_size is not None and expected_size + 4096 > remaining(MAX_FILE_BYTES + 4096):
            raise StoragePaused('临时空间不足，等待释放。', file_specific=True)
        token = uuid.uuid4().hex
        relative = f'{OUTPUT}/.cache/{job["key"]}/{token}'
        directory = safe_path(root, relative)
        directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        with (directory / 'owner.json').open('x', encoding='utf-8') as owner:
            json.dump(dict(key=job['key'], token=token), owner)
            owner.flush()
            os.fsync(owner.fileno())
        sync_directory_chain(directory, root)
        job.update(state='downloading', cache=relative, token=token, original_policy=self._active_options[1],
                   remote_identity=cloud_identity(file) if use_cloud else None)
        self._save(root, job)
        if use_cloud:
            if self.cloud_downloader is None:
                raise CloudAuthError('交大云盘读取尚不可用。')
            path, size, digest = self.cloud_downloader(file, directory, self._cancelled)
            self._fresh(root, file, check_disk=True, remote_identity=job['remote_identity'])
        else:
            path, size, digest = self.downloader(file.source_id, directory, file.size, self._cancelled)
        path = Path(path)
        if path.parent != directory or path.name != 'source.bin' or path.is_symlink():
            raise ValueError('临时下载路径不属于当前任务。')
        fingerprint = file_fingerprint(path)
        if size != fingerprint['size'] or digest != fingerprint['sha256']:
            raise ValueError('临时下载校验失败。')
        job.update(temporary_path=path.relative_to(root).as_posix(), temporary_fingerprint=fingerprint, state='downloaded')
        self._save(root, job)

    def _cleanup(self, root, file, job):
        if self._cancelled():
            raise InterruptedError()
        verify_md(root, job, full=True)
        if self._fresh(root, file):
            job.update(state='retained', error='用户已下载原件，临时副本保留。')
            self._save(root, job)
            return
        cache = safe_path(root, job['cache'])
        owner = json.loads(safe_path(cache, 'owner.json').read_text())
        if owner != dict(key=job['key'], token=job['token']) or job.get('originally_downloaded') is not False:
            raise ValueError('临时原件所有权不匹配，停止清理。')
        path = safe_path(root, job['temporary_path'])
        if (path.parent != cache or path.name != 'source.bin'
                or job['cache'] != f'{OUTPUT}/.cache/{job["key"]}/{job["token"]}'):
            raise ValueError('临时原件不在任务缓存中。')
        policy = job.get('original_policy', self._active_options[1])
        if policy == 'cloud' and self._active_options[1] != 'cloud':
            # A policy change must neither retroactively authorize an upload nor
            # discard a file whose remote readback failed.
            job.update(state='retained', error='已停用云盘转存，临时副本保留。')
            self._save(root, job)
            return
        if path.exists():
            if path.stat().st_nlink != 1 or file_fingerprint(path) != job['temporary_fingerprint']:
                raise ValueError('临时原件身份或内容变化，停止清理。')
            if self._cancelled():
                raise InterruptedError()
            if policy != 'knowledge':
                receipt = place_original(path, root, job['name'], job['temporary_fingerprint']['sha256'],
                                         policy, self.cloud)
                if receipt.get('cloud_path') and not receipt.get('readback_verified'):
                    raise ValueError('云盘原件尚未回读校验。')
                job.update(original_archive=receipt, original_policy=policy)
                self._save(root, job)
                verify_md(root, job, full=True)
                if (self._cancelled() or self._fresh(root, file)
                        or file_fingerprint(path) != job['temporary_fingerprint']):
                    raise InterruptedError()
            # 只删除私有、逐任务隔离目录中本次下载的单个普通文件。
            final = safe_path(root, job['temporary_path']).lstat()
            if (self._cancelled() or final.st_nlink != 1 or not stat.S_ISREG(final.st_mode)
                    or [final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns]
                    != job['temporary_fingerprint']['identity']):
                raise InterruptedError()
            path.unlink()
        if policy != 'knowledge' and not job.get('original_archive'):
            raise ValueError('缺少原件归档收据。')
        job.update(state='complete', cleaned=True, error=None, attempts=job['attempts'] + 1)
        self._save(root, job)
